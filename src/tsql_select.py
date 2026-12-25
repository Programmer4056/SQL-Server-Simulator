"""Lossless lexical translation of a deliberately small T-SQL SELECT TOP subset.

SQLite LIMIT applies to an entire SELECT scope. Only integer TOP values are
accepted; ambiguous compound, PERCENT, WITH TIES, and OFFSET/FETCH forms
fail visibly rather than changing query semantics. Quoted data, identifiers,
and comments are never interpreted as SELECT/TOP syntax.
"""
from __future__ import annotations
from dataclasses import dataclass
import re
from core import LabError


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int
    depth: int

    @property
    def upper(self):
        return self.text.upper()


_SCAN=re.compile(r"""--[^\r\n]*|/\*[\s\S]*?\*/|[Nn]?'(?:''|[^'])*'|"(?:""|[^"])*"|\[(?:[^\]])*\]|`(?:``|[^`])*`|[^\W\d][\w$#]*|[0-9]+|[^\s]""",re.UNICODE)


def _tokens(sql):
    depth=0
    tokens=[]
    for match in _SCAN.finditer(sql):
        text=match.group(0)
        if text.startswith(('--','/*')):
            continue
        tokens.append(Token(text,match.start(),match.end(),depth))
        if text=='(':depth+=1
        elif text==')':depth-=1
    return tokens


def translate_select_top(sql: str) -> str:
    """Translate SELECT [ALL|DISTINCT] TOP n/(n) with optional nested SELECT.

    Multiple result sets are handled elsewhere by the existing batch runner.
    """
    tokens=_tokens(sql)
    edits=[]
    for i,select in enumerate(tokens):
        if select.upper!='SELECT':continue
        n=i+1
        if n<len(tokens) and tokens[n].upper in ('ALL','DISTINCT'):n+=1
        if n>=len(tokens) or tokens[n].upper!='TOP':continue
        # A plain SQLite column called TOP (unquoted or aliased) must continue
        # to work; only parse syntactic TOP followed by a number or '('.
        if n+1>=len(tokens):continue
        first=tokens[n+1]
        if first.text!='(' and not re.fullmatch('[0-9]+',first.text):
            if first.text in ('@','-','+'):
                raise LabError('SELECT TOP accepts only a non-negative integer literal in this simulator.')
            continue
        if first.text=='(':
            if (n+3>=len(tokens) or not re.fullmatch('[0-9]+',tokens[n+2].text)
                    or tokens[n+3].text!=')'):
                raise LabError('SELECT TOP accepts only a non-negative integer literal: TOP (5).')
            literal=tokens[n+2]
            last_idx=n+3
        else:
            literal=first
            last_idx=n+1
        limit=int(literal.text)
        if limit>9_223_372_036_854_775_807:
            raise LabError('TOP value exceeds the supported integer range.')
        following=tokens[last_idx+1].upper if last_idx+1<len(tokens) else ''
        if following in ('PERCENT','WITH'):
            raise LabError('TOP PERCENT and WITH TIES are not implemented. Use an integer TOP without these modifiers.')
        if following in ('.',';','FROM',')',''):
            # No SELECT expression after TOP; do not generate a different SQL.
            raise LabError('Expected a SELECT expression after TOP.')
        # Find the SELECT scope, including a nested parenthesized subquery.
        # Reject compound queries because per-arm TOP cannot be rewritten to
        # one LIMIT without altering semantics.
        end_index=len(tokens)
        for k in range(i+1,len(tokens)):
            token=tokens[k]
            if token.depth==select.depth and token.text in (')',';'):
                end_index=k
                break
        start_index=0
        for k in range(i-1,-1,-1):
            t=tokens[k]
            if (t.text=='(' and t.depth==select.depth-1) or (t.text==';' and t.depth==select.depth):
                start_index=k+1
                break
        scope=[t.upper for t in tokens[start_index:end_index] if t.depth==select.depth]
        if set(scope)&{'UNION','INTERSECT','EXCEPT'}:
            raise LabError('TOP inside compound SELECT (UNION/INTERSECT/EXCEPT) is not implemented.')
        if set(scope)&{'LIMIT','OFFSET','FETCH'}:
            raise LabError('Do not combine TOP with LIMIT/OFFSET/FETCH in this simulator.')
        # Insert at the end of the last meaningful token so a trailing line
        # comment cannot hide the translated LIMIT clause.
        insert_after=tokens[end_index-1].end
        edits.append((tokens[n].start,tokens[last_idx].end,''))
        edits.append((insert_after,insert_after,f' LIMIT {limit}'))
    for start,end,replacement in sorted(edits,key=lambda edit:(edit[0],edit[1]),reverse=True):
        sql=sql[:start]+replacement+sql[end:]
    return sql

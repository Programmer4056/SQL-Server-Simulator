"""Restore a self-contained table export into a new local simulator database.

The editor keeps the original T-SQL. This narrow importer understands the
generator's statements, builds a fresh SQLite project, and refuses unknown
syntax rather than executing arbitrary SQL or affecting an existing database.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from core import LabDatabase, LabError, identifier, q, storage_type
from sqlserver_export import sqltype
from tsql_compat import comma_parts, split_batches, split_statements, strip_leading_comments

_HEADER = re.compile(r'^\ufeff?\s*-- SQL Server Simulator v[^\r\n]+[\r\n]+'
                     r'-- Generated: [^\r\n]+ \| Mode: (schema|both)\s*$', re.M | re.I)
_NAME = r'\[[^\W\d]\w*\]'
_TABLE = rf'\[dbo\]\s*\.\s*({_NAME})'
_FLAGS = re.I | re.S
_DB = rf"IF\s+DB_ID\(N'([^']+)'\)\s+IS\s+NULL\s+EXEC\(N'CREATE\s+DATABASE\s+({_NAME})'\)"
_OPTION = r'SET\s+(?:ANSI_NULLS|QUOTED_IDENTIFIER|ANSI_PADDING|NOCOUNT)\s+ON'
_ACTION = r'(?:NO ACTION|CASCADE|SET NULL|SET DEFAULT)'
_FK = (rf'ALTER\s+TABLE\s+{_TABLE}\s+WITH\s+CHECK\s+ADD\s+CONSTRAINT\s+({_NAME})'
       rf'\s+FOREIGN\s+KEY\s*\(([^()]*)\)\s+REFERENCES\s+{_TABLE}\s*\(([^()]*)\)'
       rf'(?:\s+ON\s+DELETE\s+({_ACTION}))?(?:\s+ON\s+UPDATE\s+({_ACTION}))?')
_COL = (rf'({_NAME})\s+([A-Z]+(?:\((?:\d+(?:,\s*\d+)?|MAX)\))?)'
        rf'(?:\s+IDENTITY\((-?\d+)\s*,\s*(-?\d+)\))?\s+(NOT\s+NULL|NULL)(?:\s+DEFAULT\s+(.+))?')
_LITERAL = re.compile(r"(?:N?'(?:''|[^'])*'|NULL|0x(?:[A-F0-9]{2})*|"
                      r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:E[+-]?\d+)?)", _FLAGS)


def is_simulator_restore_script(script: str) -> bool:
    """Recognize the export header only at the beginning of a script."""
    return _HEADER.match(script) is not None


def _identifier(bracketed):
    return identifier(bracketed[1:-1])


def _statements(script):
    script = script.removeprefix('\ufeff')
    for batch in split_batches(script):
        for statement in split_statements(batch):
            sql = strip_leading_comments(statement)
            if sql:
                yield sql


def suggest_restore_name(script: str) -> str:
    """Use the declared T-SQL database name (or a neutral name if absent)."""
    if not is_simulator_restore_script(script):
        raise LabError('Not a schema or schema-and-data Simulator export.')
    # The canonical database declaration is emitted before any tables.
    # Do not parse the data just to produce a default dialog name.
    for sql in _statements(script):
        match = re.fullmatch(_DB, sql, _FLAGS)
        if match:
            return _identifier(match[2])
        if not re.fullmatch(_OPTION, sql, _FLAGS):
            break
    return 'RestoredDatabase'


def _name_list(text):
    parts = comma_parts(text)
    if not parts or any(not re.fullmatch(_NAME, t) for t in parts):
        raise LabError('Invalid column list in exported SQL script.')
    names = [_identifier(c) for c in parts]
    if len({c.casefold() for c in names}) != len(names):
        raise LabError('Duplicate columns in exported SQL script.')
    return names


def _literal(s):
    if not _LITERAL.fullmatch(s):
        raise LabError(f'Unsupported literal in exported script: {s[:65]}')
    if s.upper() == 'NULL':
        return None
    if s[0] == "'" or s[:2].upper() == "N'":
        return s[s.index("'")+1:-1].replace("''", "'")
    if s[:2].lower() == '0x':
        return bytes.fromhex(s[2:])
    if '.' not in s and 'e' not in s.lower():
        value = int(s)
        if -(2**63) <= value < 2**63:
            return value
        raise LabError('Integer literal is outside the simulator range.')
    value = float(s)
    if not math.isfinite(value):
        raise LabError('Numerical literal is outside the simulator range.')
    return value


def _default(s):
    value = _literal(s)
    if value is None:
        return 'NULL'
    if isinstance(value, str):
        if '\0' in value:
            raise LabError('Invalid NUL in a default string.')
        return "'" + value.replace("'", "''") + "'"
    if isinstance(value, bytes):
        return "X'" + value.hex() + "'"
    return repr(value)


def _parse_table(table, definitions):
    cols = {}
    primary = None
    uniques = []
    for definition in comma_parts(definitions):
        constraint = re.fullmatch(rf'CONSTRAINT\s+{_NAME}\s+(PRIMARY\s+KEY|UNIQUE)\s*\((.*)\)', definition, _FLAGS)
        if constraint:
            keys = _name_list(constraint[2])
            if constraint[1].upper() == 'UNIQUE':
                uniques.append(keys)
            elif primary is None:
                primary = keys
            else:
                raise LabError(f'Duplicate primary key in {table}.')
            continue
        match = re.fullmatch(_COL, definition, _FLAGS)
        if not match:
            raise LabError(f'Unsupported column definition in {table}: {definition[:100]}')
        name, typ = _identifier(match[1]), sqltype(match[2])
        if name.casefold() in {c.casefold() for c in cols}:
            raise LabError(f'Duplicate column in {table}: {name}.')
        ids = (int(match[3]), int(match[4])) if match[3] is not None else None
        cols[name] = (typ, match[5].upper() != 'NULL', ids, match[6])
    if not primary or not set(primary).issubset(cols) or any(not set(keys).issubset(cols) for keys in uniques):
        raise LabError(f'Invalid keys in {table}.')
    identities = [name for name, (_, _, ids, _) in cols.items() if ids is not None]
    if identities:
        col = identities[0]
        typ, _, (seed, inc), default = cols[col]
        if (identities != primary or len(identities) != 1 or typ not in ('INT','BIGINT','SMALLINT','TINYINT')
                or default is not None or not inc or abs(seed)>10**12 or abs(inc)>10**9):
            raise LabError(f'Unsupported IDENTITY definition in {table}.')
    return cols, primary, uniques, identities


def _parse(script):
    if not is_simulator_restore_script(script):
        raise LabError('Not a schema or schema-and-data Simulator export.')
    completed_name = None
    used_name = None
    tables = {}
    indices, inserts, fks = [], [], {}
    checked = set()
    enabled_id = None
    for sql in _statements(script):
        if re.fullmatch(_OPTION, sql, _FLAGS):
            continue
        if m := re.fullmatch(_DB, sql, _FLAGS):
            name = _identifier(m[2])
            if completed_name is not None or name != m[1]:
                raise LabError('Mismatched or duplicate CREATE DATABASE header.')
            completed_name = name
        elif m := re.fullmatch(rf'USE\s+({_NAME})', sql, _FLAGS):
            if used_name is not None or _identifier(m[1]) != completed_name:
                raise LabError('Mismatched or duplicate USE header.')
            used_name = completed_name
        elif m := re.fullmatch(rf'CREATE\s+TABLE\s+{_TABLE}\s*\((.+)\)', sql, _FLAGS):
            table = _identifier(m[1])
            if table.casefold() in (t.casefold() for t in tables):
                raise LabError(f'Duplicate table in exported script: {table}.')
            tables[table] = _parse_table(table, m[2])
        elif m := re.fullmatch(rf'CREATE\s+(UNIQUE\s+)?INDEX\s+({_NAME})\s+ON\s+{_TABLE}\s*\((.+)\)', sql, _FLAGS):
            indices.append((bool(m[1]), _identifier(m[2]), _identifier(m[3]), _name_list(m[4])))
        elif m := re.fullmatch(rf'SET\s+IDENTITY_INSERT\s+{_TABLE}\s+(ON|OFF)', sql, _FLAGS):
            table = _identifier(m[1])
            if table not in tables or not tables[table][3]:
                raise LabError(f'Invalid IDENTITY_INSERT table: {table}.')
            if m[2].upper() == 'ON' and enabled_id is None:
                enabled_id = table
            elif m[2].upper() == 'OFF' and enabled_id == table:
                enabled_id = None
            else:
                raise LabError('Unbalanced IDENTITY_INSERT in export.')
        elif m := re.fullmatch(rf'INSERT\s+INTO\s+{_TABLE}\s*\(([^()]*)\)\s+VALUES\s*\((.*)\)', sql, _FLAGS):
            table = _identifier(m[1])
            columns = _name_list(m[2])
            values = [_literal(x) for x in comma_parts(m[3])]
            if (table not in tables or len(columns) != len(values)
                    or not set(columns).issubset(tables[table][0])):
                raise LabError(f'Invalid INSERT columns for {table}.')
            if set(columns) & set(tables[table][3]) and enabled_id != table:
                raise LabError(f'IDENTITY_INSERT is not enabled for {table}.')
            inserts.append((table, columns, values))
        elif m := re.fullmatch(_FK, sql, _FLAGS):
            table, constraint, parent = (_identifier(m[i]) for i in (1, 2, 4))
            child_cols, parent_cols = _name_list(m[3]), _name_list(m[5])
            if (table not in tables or parent not in tables or len(child_cols) != len(parent_cols)
                    or not set(child_cols).issubset(tables[table][0]) or not set(parent_cols).issubset(tables[parent][0])
                    or (table, constraint) in fks):
                raise LabError(f'Invalid foreign key {constraint}.')
            fks[table, constraint] = (child_cols, parent, parent_cols,
                                      (m[6] or 'NO ACTION').upper(), (m[7] or 'NO ACTION').upper())
        elif m := re.fullmatch(rf'ALTER\s+TABLE\s+{_TABLE}\s+CHECK\s+CONSTRAINT\s+({_NAME})', sql, _FLAGS):
            key = tuple(_identifier(m[i]) for i in (1, 2))
            if key not in fks:
                raise LabError(f'Unknown FK constraint {key[1]}.')
            checked.add(key)
        else:
            raise LabError(f'Unsupported statement in exported script: {sql[:110]}')
    if not tables or completed_name != used_name or enabled_id is not None or set(fks) != checked:
        raise LabError('Incomplete table export: database header, IDENTITY or FK declarations do not match.')
    if _HEADER.match(script)[1].lower() == 'schema' and inserts:
        raise LabError('Schema-only export contains INSERT statements.')
    return tables, indices, inserts, fks


def _sql_columns(names):
    return '(' + ', '.join(map(q, names)) + ')'


def _populate(db, parsed):
    tables, indices, inserts, fks = parsed
    connection = db.connection
    with connection:
        connection.execute('BEGIN')
        connection.execute('PRAGMA defer_foreign_keys=ON')
        for table, (columns, pk, uniques, identities) in tables.items():
            defs = []
            for name, (typ, required, ids, default) in columns.items():
                stem = f'{q(name)} {storage_type(typ, ids is not None)}'
                if ids is not None:
                    stem += ' PRIMARY KEY AUTOINCREMENT'
                elif required or name in pk:
                    stem += ' NOT NULL'
                if default is not None:
                    stem += ' DEFAULT ' + _default(default)
                if m := re.fullmatch(r'(?:N?VARCHAR|N?CHAR)\((\d+)\)', typ):
                    stem += f' CHECK ({q(name)} IS NULL OR length({q(name)})<={int(m[1])})'
                defs.append(stem)
            if not identities:
                defs.append('PRIMARY KEY '+_sql_columns(pk))
            defs.extend('UNIQUE '+_sql_columns(cols) for cols in uniques)
            for (child, constraint), (locals_, parent, remote, delete, update) in fks.items():
                if child == table:
                    defs.append(f'CONSTRAINT {q(constraint)} FOREIGN KEY '+_sql_columns(locals_)
                                + f' REFERENCES {q(parent)} '+_sql_columns(remote)
                                + f' ON DELETE {delete} ON UPDATE {update}')
            connection.execute(f'CREATE TABLE {q(table)} (' + ', '.join(defs) + ')')
            connection.executemany('INSERT INTO __lab_column_types VALUES(?,?,?)',
                                   [(table, name, data[0]) for name, data in columns.items()])
        for unique, name, table, columns in indices:
            if table not in tables or not set(columns).issubset(tables[table][0]):
                raise LabError(f'Invalid index {name}.')
            connection.execute('CREATE '+('UNIQUE ' if unique else '')+
                               f'INDEX {q(name)} ON {q(table)} '+_sql_columns(columns))
        for table, cols, values in inserts:
            connection.execute(f'INSERT INTO {q(table)} '+_sql_columns(cols)
                               + ' VALUES ('+', '.join('?' for _ in cols)+')', values)
        # Install non-standard IDENTITY trigger after loading explicit values, so it
        # cannot rewrite their original primary keys or invalidate referencing data.
        for table, (cols, _, _, identities) in tables.items():
            if identities:
                col = identities[0]
                seed, inc = cols[col][2]
                aggregate = 'MAX' if inc > 0 else 'MIN'
                last = connection.execute(f'SELECT {aggregate}({q(col)}) FROM {q(table)}').fetchone()[0]
                next_val = seed if last is None else last + inc
                if not -(2**63) <= next_val < 2**63:
                    raise LabError(f'IDENTITY next value is out of range in {table}.')
                connection.execute('INSERT INTO __lab_identity VALUES(?,?,?,?,?)', (table,col,seed,inc,next_val))
                db._install_identity_trigger(table)
        violations = db.check_integrity()
        if violations:
            raise LabError(f"Foreign key validation failed in {violations[0]['table']}.")


def restore_simulator_script(script: str, destination: Path) -> LabDatabase:
    """Validate an exporter-format script and open its restored project."""
    parsed = _parse(script)
    destination = Path(destination).expanduser().absolute()
    if destination.suffix.lower() not in ('.db','.sqlite','.sqlite3'):
        raise LabError('Restore destination must use .db, .sqlite, or .sqlite3.')
    if destination.exists() or destination.is_symlink():
        raise LabError('The destination already exists. Choose a new database file.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.simulator-restore-', suffix='.db', dir=destination.parent)
    os.close(fd)
    try:
        try:
            db = LabDatabase(temporary)
            try:
                _populate(db, parsed)
            finally:
                db.close()
            # Atomic publication without replacing an existing file, even if a
            # competing process created it between the initial check and now.
            os.link(temporary, destination)
        except FileExistsError as exc:
            raise LabError('The destination already exists. Choose a new database file.') from exc
        except (OSError, sqlite3.Error) as exc:
            raise LabError(f'Script restore failed: {exc}') from exc
    finally:
        Path(temporary).unlink(missing_ok=True)
    return LabDatabase(destination)

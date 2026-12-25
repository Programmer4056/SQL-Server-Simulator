"""Lossless visual FK addition for shared-PK and independent UNIQUE-FK 1:1.

Use SQLite's transaction/legacy rename procedure, preserving the exact original
table constraint definitions and SQL for indexes/triggers. Only add a FK,
uniqueness, and (when requested) nullability; never reassign existing values.
"""
from __future__ import annotations
import re
import sqlite3
from core import LabError, identifier, q, storage_type


def _quote(value):
    """Quote arbitrary SQLite metadata identifiers (including index names)."""
    return '"' + str(value).replace('"', '""') + '"'


def _index_keys(connection, name):
    return [r for r in connection.execute(f'PRAGMA index_xinfo({_quote(name)})') if int(r['key'])]


def parent_key_collation(db, table, column):
    """Collation used by the referenced single-column PK."""
    for idx in db.connection.execute(f'PRAGMA index_list({q(table)})'):
        if idx['origin'] != 'pk':
            continue
        keys=_index_keys(db.connection,idx['name'])
        if len(keys)==1 and (keys[0]['name'] or '').casefold()==column.casefold():
            collation=keys[0]['coll'] or 'BINARY'
            if collation.upper() not in ('BINARY','NOCASE','RTRIM'):
                raise LabError('Custom parent key collations are not supported for visual 1:1; no records changed.')
            return collation.upper()
    return 'BINARY'  # INTEGER PRIMARY KEY rowid alias.


def has_unique_field(db, table, column, *, collation=None):
    """Check a real, non-partial single-column uniqueness rule."""
    columns=db.columns(table)
    pk=[r for r in columns if r['pk']]
    if (len(pk)==1 and pk[0]['name'].casefold()==column.casefold()
            and pk[0]['type'].strip().upper()=='INTEGER'
            and not any(r['origin']=='pk' for r in db.connection.execute(f'PRAGMA index_list({q(table)})'))):
        # INTEGER PRIMARY KEY rowid alias is genuinely unique.
        return True
    for idx in db.connection.execute(f'PRAGMA index_list({q(table)})'):
        if not idx['unique'] or idx['partial']:
            continue
        keys=_index_keys(db.connection,idx['name'])
        if (len(keys)==1 and (keys[0]['name'] or '').casefold()==column.casefold()
                and (collation is None or (keys[0]['coll'] or 'BINARY').upper()==collation.upper())):
            return True
    return False


def duplicate_nonnull_field(db, table, column, collation):
    return bool(db.connection.execute(
        f'SELECT 1 FROM {q(table)} WHERE {q(column)} IS NOT NULL '
        f'GROUP BY {q(column)} COLLATE {_quote(collation)} HAVING COUNT(*)>1 LIMIT 1').fetchone())


def _table_definitions(ddl):
    """Split a CREATE TABLE body at real top-level commas, preserving SQL."""
    if not re.match(r'^\s*CREATE\s+TABLE\b',ddl,re.I):
        raise LabError('Only ordinary CREATE TABLE schemas can be linked visually; no records changed.')
    parts=[]; first=None; start=None; depth=0; i=0; quote=None; comment=None
    while i<len(ddl):
        char=ddl[i]; nextchar=ddl[i+1] if i+1<len(ddl) else ''
        if comment=='line':
            if char in '\r\n': comment=None
            i+=1; continue
        if comment=='block':
            if char=='*' and nextchar=='/': comment=None; i+=2; continue
            i+=1; continue
        if quote:
            if char==quote:
                if quote in ("'",'"','`') and nextchar==quote:
                    i+=2;continue
                quote=None
            i+=1;continue
        if char=='-' and nextchar=='-':comment='line';i+=2;continue
        if char=='/' and nextchar=='*':comment='block';i+=2;continue
        if char in ("'",'"','`','['):quote=']' if char=='[' else char;i+=1;continue
        if char=='(':
            if first is None:first=i; start=i+1
            depth+=1
        elif char==')':
            depth-=1
            if first is not None and depth==0:
                parts.append(ddl[start:i])
                return ddl[:first],parts,ddl[i+1:]
        elif char==',' and depth==1:
            parts.append(ddl[start:i]);start=i+1
        i+=1
    raise LabError('The table definition could not be read safely; no records changed.')


def _definition_name(part):
    leading=re.sub(r'^(?:\s+|--[^\r\n]*(?:\r?\n|$)|/\*[\s\S]*?\*/)+','',part)
    hit=re.match(r'(?:"((?:""|[^"])*)"|\[([^\]]*)\]|`((?:``|[^`])*)`|([^\W\d]\w*))',leading)
    if not hit:return None
    for n,v in enumerate(hit.groups()):
        if v is not None:return v.replace('""','"') if n==0 else v.replace('``','`') if n==2 else v


def _rows_equal(connection, first, second, columns):
    # Include SQLite types in this comparison; primary key/rowid keeps rows
    # distinct, and a second EXCEPT catches both missing and altered values.
    plain=', '.join(_quote(c) for c in columns)
    typed=', '.join(f'typeof({_quote(c)})' for c in columns)
    fields=plain+', '+typed
    a=f'SELECT {fields} FROM {first}'
    b=f'SELECT {fields} FROM {second}'
    return (connection.execute(f'SELECT COUNT(*) FROM {first}').fetchone()[0]
            ==connection.execute(f'SELECT COUNT(*) FROM {second}').fetchone()[0]
            and connection.execute(f'{a} EXCEPT {b} LIMIT 1').fetchone() is None
            and connection.execute(f'{b} EXCEPT {a} LIMIT 1').fetchone() is None)


def add_one_to_one_fk(db, parent, child, field, *, required):
    """Atomically add a UNIQUE FK while retaining rows, constraints and objects."""
    conn=db.connection
    parent_pk=db.primary_key(parent)['name']
    collation=parent_key_collation(db,parent,parent_pk)
    logical=db.logical_type(parent,parent_pk)
    current=next((c for c in db.columns(child) if c['name'].casefold()==field.casefold()),None)
    if current:field=current['name']
    if conn.in_transaction:
        raise LabError('Finish or save pending database changes before creating a one-to-one relationship. No records changed.')
    saved_fk=int(conn.execute('PRAGMA foreign_keys').fetchone()[0])
    if not saved_fk:
        raise LabError('Foreign key enforcement is disabled. Reopen the database before creating a relationship.')
    saved_legacy=int(conn.execute('PRAGMA legacy_alter_table').fetchone()[0])
    old_name='__lab_one_to_one_old'
    old_ref=_quote(old_name);child_ref=q(child)
    try:
        # SQLite requires foreign_keys OFF outside a transaction for a schema
        # rebuild. Legacy rename keeps inbound FKs, views and other objects
        # referring to the original table name. Restore both flags in finally.
        conn.execute('PRAGMA foreign_keys=OFF')
        conn.execute('PRAGMA legacy_alter_table=ON')
        conn.execute('BEGIN IMMEDIATE')
        # Revalidate under the write lock rather than trusting pre-dialog state.
        db.validate_field_link(parent,parent_pk,child,field,'1:1',required)
        current=next((c for c in db.columns(child) if c['name'].casefold()==field.casefold()),None)
        if current:field=current['name']
        if conn.execute('PRAGMA foreign_key_check').fetchone() is not None:
            raise LabError('Existing database contains invalid foreign keys. Correct them before linking. No records changed.')
        if conn.execute('SELECT 1 FROM sqlite_master WHERE name=?',(old_name,)).fetchone():
            raise LabError('A temporary migration object already exists. No records changed.')
        original=conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(child,)).fetchone()
        if not original or not original[0]:raise LabError('Original CREATE TABLE statement not found.')
        prefix, definitions, suffix=_table_definitions(original[0])
        xcols=list(conn.execute(f'PRAGMA table_xinfo({child_ref})'))
        if any(int(c['hidden']) not in (0,2,3) for c in xcols):
            raise LabError('A virtual table or unsupported hidden column cannot be migrated visually.')
        all_names=[c['name'] for c in xcols]
        copied=[c['name'] for c in xcols if not c['hidden']]
        if not copied:raise LabError('No writable columns available for a safe rebuild.')
        if current is None:
            newdef=f'{q(field)} {storage_type(logical)}'
            if required:newdef+=' NOT NULL'
            size=re.fullmatch(r'(?:N?VARCHAR|N?CHAR)\((\d+)\)',logical)
            if size:newdef+=f' CHECK ({q(field)} IS NULL OR length({q(field)})<={int(size.group(1))})'
            # SQLite requires columns before table-level constraints.
            first_constraint=next((n for n,part in enumerate(definitions)
                                  if re.match(r'^\s*(?:CONSTRAINT|PRIMARY\s+KEY|UNIQUE\s*\(|CHECK\s*\(|FOREIGN\s+KEY)\b',part,re.I)),len(definitions))
            # Table constraints with leading comments are possible. Locate first
            # definition not matching an actual preexisting column identifier.
            first_constraint=next((n for n,part in enumerate(definitions)
                                   if (_definition_name(part) or '').casefold() not in {x.casefold() for x in all_names}),first_constraint)
            definitions.insert(first_constraint,'\n    '+newdef)
        elif required and not current['notnull']:
            found=[n for n,part in enumerate(definitions)
                   if (_definition_name(part) or '').casefold()==field.casefold()]
            if len(found)!=1:
                raise LabError('The selected FK column declaration could not be mapped safely.')
            definitions[found[0]]+='\n NOT NULL'
        if current is None or not has_unique_field(db,child,field,collation=collation):
            definitions.append(f'\n UNIQUE ({q(field)} COLLATE {_quote(collation)})')
        definitions.append(f'\n FOREIGN KEY ({q(field)}) REFERENCES {q(parent)} ({q(parent_pk)})')
        newddl=prefix+'('+',\n'.join(definitions)+')'+suffix

        # Preserve all explicit indexes and triggers exactly. Implicit UNIQUE/
        # PK indexes are rebuilt from the original CREATE TABLE definitions.
        objects=list(conn.execute("SELECT name,type,sql FROM sqlite_master WHERE tbl_name=? "
                                  "AND type IN ('index','trigger') AND sql IS NOT NULL ORDER BY type,name",(child,)))
        # Preserve rowid for non-integer rowid PKs. WITHOUT ROWID tables
        # inherently use their declared PK, already copied below.
        comparison=list(all_names)
        if not re.search(r'\bWITHOUT\s+ROWID\b',suffix,re.I):
            aliases=[alias for alias in ('rowid','_rowid_','oid') if alias.casefold() not in {n.casefold() for n in all_names}]
            if aliases:
                # If INTEGER PK is a rowid alias copying the PK is enough (and
                # including rowid as well would be redundant).
                pkcols=[c for c in xcols if c['pk']]
                is_alias=(len(pkcols)==1 and pkcols[0]['type'].strip().upper()=='INTEGER'
                          and not any(r['origin']=='pk' for r in conn.execute(f'PRAGMA index_list({child_ref})')))
                if not is_alias:
                    copied.insert(0,aliases[0]);comparison.insert(0,aliases[0])
            else:
                raise LabError('All SQLite rowid aliases are shadowed. Visual migration cannot guarantee row identity.')
        sequence=None
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone():
            seq=conn.execute('SELECT seq FROM sqlite_sequence WHERE name=?',(child,)).fetchone()
            if seq:sequence=seq[0]

        conn.execute(f'ALTER TABLE {child_ref} RENAME TO {old_ref}')
        conn.execute(newddl)
        names=', '.join(_quote(c) for c in copied)
        conn.execute(f'INSERT INTO {child_ref} ({names}) SELECT {names} FROM {old_ref}')
        if not _rows_equal(conn,old_ref,child_ref,comparison):
            raise LabError('Copied rows do not match the original values. Migration rolled back.')
        conn.execute(f'DROP TABLE {old_ref}')
        for obj in objects:
            conn.execute(obj['sql'])
        if sequence is not None:
            conn.execute('UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name=?',(sequence,child))
        if current is None:
            conn.execute('INSERT INTO __lab_column_types VALUES (?,?,?)',(child,field,logical))
        conn.execute('INSERT INTO __lab_relationships(kind,parent,child,fk_column,bridge) VALUES(?,?,?,?,?)',
                     ('1:1',parent,child,field,''))
        # Full validation catches invalid inbound/composite FKs or a failed
        # preservation of the existing parent/child references.
        if conn.execute('PRAGMA foreign_key_check').fetchone() is not None:
            raise LabError('Referential integrity would be violated. Migration rolled back.')
        if not has_unique_field(db,child,field,collation=collation):
            raise LabError('Unique FK could not be verified. Migration rolled back.')
        for obj in objects:
            restored=conn.execute('SELECT sql FROM sqlite_master WHERE type=? AND name=?',(obj['type'],obj['name'])).fetchone()
            if not restored or restored[0]!=obj['sql']:
                raise LabError('An existing index or trigger could not be preserved exactly. Migration rolled back.')
        conn.commit()
    except Exception as exc:
        if conn.in_transaction:conn.rollback()
        raise LabError(f'One-to-one relationship not saved; no records changed: {exc}') from exc
    finally:
        conn.execute(f'PRAGMA legacy_alter_table={saved_legacy}')
        conn.execute(f'PRAGMA foreign_keys={saved_fk}')
    return f'{parent}.{parent_pk} (PK) ↔ {child}.{field} (UNIQUE FK)'

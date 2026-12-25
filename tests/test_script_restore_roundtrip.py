"""Round-trip the exact .sql text emitted by Generate Scripts."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from core import Column, LabDatabase, LabError
from model_ext import insert_data
from script_restore import is_simulator_restore_script, restore_simulator_script, suggest_restore_name
from sql_script_loader import read_sql_script
from sqlserver_export import export_script, make_script


class ScriptRoundtrip(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = LabDatabase(self.root / 'Source.db')
        self.addCleanup(self.db.close)
        self.db.create_table('ZParent', [Column('ID','INT',True,True,True,100,5), Column('Name','NVARCHAR(50)')])
        self.db.create_table('AChild', [Column('ID','INT',True,True,True), Column('Note','NVARCHAR(50)')])
        self.db.one_to_many('ZParent','AChild','ParentID',False)
        self.db.create_table('Course', [Column('ID','INT',True,True,True)])
        self.db.many_to_many('ZParent','Course','Enrollment','surrogate')
        with self.db.connection:
            self.db.connection.execute('CREATE INDEX idxchild ON [AChild] ([Note])')
            self.db.connection.execute('CREATE TABLE [مواد] ([ID] INT NOT NULL PRIMARY KEY, Payload VARBINARY(10), Label NVARCHAR(30) DEFAULT \'سلام\')')
            self.db.connection.execute('INSERT INTO [مواد] (ID,Payload) VALUES (?,?)', (1,b'\x00\xff'))
        insert_data(self.db, 'ZParent', {'Name':"علی's, test\nGO"})
        insert_data(self.db, 'AChild', {'Note':'test; value', 'ParentID':100})
        insert_data(self.db, 'Course', {})
        insert_data(self.db, 'Enrollment', {'ZParent_ID':100, 'Course_ID':1})

    def test_roundtrip_file_restores_data_and_schema(self):
        path = self.root / 'school.sql'
        export_script(self.db, path, self.db.tables(), database_name='School')
        script = read_sql_script(path)
        self.assertTrue(is_simulator_restore_script(script))
        self.assertEqual(suggest_restore_name(script), 'School')
        restored = restore_simulator_script(script, self.root / 'School.db')
        self.addCleanup(restored.close)
        self.assertEqual(restored.tables(), self.db.tables())
        self.assertEqual(restored.logical_type('ZParent','ID'), 'INT')
        self.assertEqual(tuple(restored.connection.execute('SELECT * FROM ZParent').fetchone()),(100,"علی's, test\nGO"))
        self.assertEqual(tuple(restored.connection.execute('SELECT * FROM AChild').fetchone()),(1,'test; value',100))
        self.assertEqual(tuple(restored.connection.execute('SELECT * FROM [مواد]').fetchone()),(1,b'\x00\xff','سلام'))
        self.assertEqual(restored.check_integrity(),[])
        self.assertEqual(len(restored.foreign_keys('Enrollment')),2)
        with self.assertRaises(LabError):
            insert_data(restored,'Enrollment',{'ZParent_ID':100,'Course_ID':1})
        self.assertEqual(insert_data(restored,'ZParent',{'Name':'next'})[0],105)
        self.assertTrue(restored.connection.execute('PRAGMA index_list(AChild)').fetchall())

    def test_export_bytes_preserve_all_original_line_endings_and_roundtrip(self):
        # Real database literals containing LF, CRLF, CR and mixed endings.
        # Never normalize expected data or the generated script on read.
        values=['LF\nGO','CRLF\r\nGO','CR\rGO',"علی's,\r\nخط\nسطر\rپایان"]
        self.db.create_table('LineEndings',[Column('ID','INT',True),Column('Body','NVARCHAR(MAX)')])
        for index,value in enumerate(values,1):
            insert_data(self.db,'LineEndings',{'ID':index,'Body':value})
        path=self.root/'line_endings.sql'
        export_script(self.db,path,['LineEndings'],database_name='LineEndings')
        raw=path.read_bytes()
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf'))
        for value in values:
            expected_literal=("N'"+value.replace("'","''")+"'").encode('utf-8')
            self.assertIn(expected_literal,raw)
        self.assertNotIn(b"N'LF\r\nGO'",raw) # previous Windows text-mode corruption
        restored=restore_simulator_script(read_sql_script(path),self.root/'LineEndings.db')
        self.addCleanup(restored.close)
        self.assertEqual([row[0] for row in restored.connection.execute('SELECT Body FROM LineEndings ORDER BY ID')],values)

    def test_schema_only(self):
        text = make_script(self.db, self.db.tables(), mode='schema')
        self.assertEqual(suggest_restore_name(text),'RestoredDatabase')
        db = restore_simulator_script(text, self.root / 'Empty.db')
        self.addCleanup(db.close)
        self.assertEqual(db.connection.execute('SELECT COUNT(*) FROM ZParent').fetchone()[0],0)
        self.assertEqual(insert_data(db,'ZParent',{'Name':'first'})[0],100)

    def test_existing_destination_left_intact(self):
        text = make_script(self.db,['ZParent'],database_name='Source')
        where = self.db.path
        before = where.read_bytes()
        with self.assertRaisesRegex(LabError,'already exists'):
            restore_simulator_script(text,where)
        self.assertEqual(where.read_bytes(),before)

    def test_unknown_statement_and_bad_fk_leave_no_output(self):
        text = make_script(self.db,['ZParent','AChild'])
        dest = self.root/'Bad.db'
        with self.assertRaisesRegex(LabError,'Unsupported statement'):
            restore_simulator_script(text + '\nDROP TABLE [dbo].[ZParent];\n', dest)
        self.assertFalse(dest.exists())
        bad = text.replace("N'test; value', 100", "N'test; value', 101")
        self.assertNotEqual(bad,text)
        with self.assertRaisesRegex(LabError,'Foreign key validation failed'):
            restore_simulator_script(bad,dest)
        self.assertFalse(dest.exists())
        self.assertFalse(list(self.root.glob('.simulator-restore-*')))

    def test_data_only_not_classified(self):
        self.assertFalse(is_simulator_restore_script(make_script(self.db,['ZParent'],mode='data')))
        self.assertFalse(is_simulator_restore_script('SELECT 1'))

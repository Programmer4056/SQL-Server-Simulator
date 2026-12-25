"""Safe shared-PK/independent UNIQUE FK visual 1:1 regression cases."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from core import LabDatabase,LabError,Column
from locale_support import error_summary
from sqlserver_export import make_script

def _seed_schema(db):
    """Synthetic schema reproducing an independent unique FK and inbound FK."""
    db.connection.executescript("""
    CREATE TABLE Parent (ID INT PRIMARY KEY NOT NULL);
    CREATE TABLE Other (ID INT PRIMARY KEY NOT NULL);
    CREATE TABLE Child (
        ID INT PRIMARY KEY NOT NULL,
        ParentID INT NOT NULL UNIQUE,
        OtherID INT UNIQUE,
        Data NVARCHAR(30) DEFAULT 'x' CHECK(length(Data)<=30),
        FOREIGN KEY (OtherID) REFERENCES Other(ID) ON DELETE CASCADE
    );
    CREATE TABLE Incoming (
        ID INT PRIMARY KEY NOT NULL,
        ChildID INT NOT NULL REFERENCES Child(ID) ON DELETE CASCADE
    );
    CREATE TABLE Audit (ID INT);
    CREATE INDEX ChildDataIndex ON Child(Data);
    CREATE TRIGGER ChildAudit AFTER INSERT ON Child
    BEGIN INSERT INTO Audit(ID) VALUES (new.ID); END;
    CREATE VIEW ChildView AS SELECT ID,ParentID,Data FROM Child;
    INSERT INTO Parent VALUES (1),(2),(3);
    INSERT INTO Other VALUES (1),(2),(3);
    INSERT INTO Child(ID,ParentID,OtherID,Data) VALUES (11,1,1,'one'),(12,2,2,'two');
    INSERT INTO Incoming VALUES (21,11),(22,12);
    """)
    db.connection.commit()

class UniqueFkTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=LabDatabase(Path(self.temp.name)/'test.db')
    def tearDown(self):
        self.db.close();self.temp.cleanup()
    def rows(self,query):
        return [tuple(r) for r in self.db.connection.execute(query)]
    def snapshot(self):
        return {t:self.rows(f'SELECT * FROM "{t}" ORDER BY rowid')
                for t in self.db.tables()}
    def test_preserves_populated_inbound_fk_data_constraints_index_trigger_and_view(self):
        _seed_schema(self.db)
        data=self.snapshot()
        objects=dict(self.rows("SELECT name,sql FROM sqlite_master WHERE name IN ('ChildDataIndex','ChildAudit','ChildView','Incoming')"))
        child_rowids=self.rows('SELECT rowid,* FROM Child ORDER BY rowid')
        self.db.connect_fields('Parent','ID','Child','ParentID',kind='1:1',required=True)
        self.assertEqual(data,self.snapshot())
        self.assertEqual(child_rowids,self.rows('SELECT rowid,* FROM Child ORDER BY rowid'))
        self.assertEqual(objects,dict(self.rows("SELECT name,sql FROM sqlite_master WHERE name IN ('ChildDataIndex','ChildAudit','ChildView','Incoming')")))
        self.assertEqual(self.rows('SELECT * FROM ChildView ORDER BY ID'),[(11,1,'one'),(12,2,'two')])
        self.assertEqual(self.db.check_integrity(),[])
        self.assertTrue(any(f['table']=='Parent' and f['from']=='ParentID' for f in self.db.foreign_keys('Child')))
        self.assertTrue(any(f['table']=='Other' and f['on_delete']=='CASCADE' for f in self.db.foreign_keys('Child')))
        self.assertTrue(any(f['table']=='Child' and f['on_delete']=='CASCADE' for f in self.db.foreign_keys('Incoming')))
        self.assertTrue(self.db.is_unique_field('Child','ParentID'))
        self.assertEqual([l['kind'] for l in self.db.links() if l['parent']=='Parent' and l['child']=='Child'],['1:1'])
        self.db.execute("INSERT INTO Child (ID,ParentID,OtherID) VALUES (13,3,3);")
        self.assertEqual(self.rows('SELECT Data FROM Child WHERE ID=13'),[('x',)])
        self.assertEqual(self.rows('SELECT ID FROM Audit ORDER BY ID'),[(11,),(12,),(13,)])
        before=self.snapshot()
        with self.assertRaisesRegex(LabError,'UNIQUE constraint failed'):
            self.db.execute('INSERT INTO Child(ID,ParentID) VALUES (14,1);')
        with self.assertRaisesRegex(LabError,'FOREIGN KEY constraint failed'):
            self.db.execute('INSERT INTO Child(ID,ParentID) VALUES (14,99);')
        with self.assertRaisesRegex(LabError,'CHECK constraint failed'):
            self.db.execute("UPDATE Child SET Data='123456789012345678901234567890X' WHERE ID=11;")
        self.assertEqual(self.snapshot(),before)
        # Incoming ON DELETE CASCADE still works when explicitly deleting a
        # record after migration; it must not have run during the rebuild.
        self.db.execute('DELETE FROM Child WHERE ID=11;')
        self.assertEqual(self.rows('SELECT * FROM Incoming'),[(22,12)])
    def test_duplicate_nonnull_values_are_rejected_without_any_changes(self):
        self.db.connection.executescript("""
        CREATE TABLE Parent (ID INT PRIMARY KEY);
        CREATE TABLE Child (ID INT PRIMARY KEY, ParentID INT);
        INSERT INTO Parent VALUES (1);
        INSERT INTO Child VALUES (11,1),(12,1);
        """)
        before=self.snapshot()
        original=self.rows("SELECT sql FROM sqlite_master WHERE name='Child'")
        with self.assertRaisesRegex(LabError,'duplicate non-NULL') as exc:
            self.db.connect_fields('Parent','ID','Child','ParentID',kind='1:1')
        self.assertIn('تکراری',error_summary(exc.exception,'fa'))
        self.assertEqual(before,self.snapshot())
        self.assertEqual(original,self.rows("SELECT sql FROM sqlite_master WHERE name='Child'"))
        self.assertEqual(self.db.foreign_keys('Child'),[])
        self.assertEqual(self.db.connection.execute('PRAGMA foreign_keys').fetchone()[0],1)
    def test_orphan_and_required_null_values_are_rejected(self):
        self.db.connection.executescript("""
        CREATE TABLE Parent (ID INT PRIMARY KEY);
        CREATE TABLE Child (ID INT PRIMARY KEY, ParentID INT);
        INSERT INTO Parent VALUES (1);
        INSERT INTO Child VALUES (11,99),(12,NULL);
        """)
        before=self.snapshot()
        with self.assertRaisesRegex(LabError,'Referential integrity'):
            self.db.connect_fields('Parent','ID','Child','ParentID',kind='1:1')
        with self.assertRaisesRegex(LabError,'Required foreign key contains NULL'):
            self.db.connect_fields('Parent','ID','Child','ParentID',kind='1:1',required=True)
        self.assertEqual(self.snapshot(),before)
    def test_add_unique_constraint_to_existing_field_and_preserve_pk(self):
        self.db.connection.executescript("""
        CREATE TABLE Parent (ID INT PRIMARY KEY);
        CREATE TABLE Child (ID INT PRIMARY KEY, ParentID INT);
        INSERT INTO Parent VALUES (1),(2);
        INSERT INTO Child VALUES (11,1),(12,NULL),(13,NULL);
        """)
        before=self.snapshot()
        self.db.connect_fields('Parent','ID','Child','ParentID',kind='1:1',required=False)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.db.primary_key('Child')['name'],'ID')
        self.assertTrue(self.db.is_unique_field('Child','ParentID'))
        self.db.execute('UPDATE Child SET ParentID=2 WHERE ID=12;')
        with self.assertRaisesRegex(LabError,'UNIQUE constraint failed'):
            self.db.execute('UPDATE Child SET ParentID=2 WHERE ID=13;')
        self.assertEqual(self.db.check_integrity(),[])
    def test_required_new_or_existing_fk_behaves_correctly(self):
        self.db.connection.executescript("""
        CREATE TABLE Parent (ID INT PRIMARY KEY);
        CREATE TABLE Child (ID INT PRIMARY KEY, ParentID INT);
        INSERT INTO Parent VALUES (1),(2);
        INSERT INTO Child VALUES (11,1);
        """)
        self.db.connect_fields('Parent','ID','Child','ParentID',kind='1:1',required=True)
        self.assertTrue(next(c['notnull'] for c in self.db.columns('Child') if c['name']=='ParentID'))
        with self.assertRaisesRegex(LabError,'NOT NULL constraint failed'):
            self.db.execute('INSERT INTO Child(ID) VALUES (12);')
        self.db.execute('CREATE TABLE NewChild (ID INT PRIMARY KEY, Name TEXT, UNIQUE(Name));')
        self.db.connect_fields('Parent','ID','NewChild','RefID',kind='1:1',required=True)
        self.assertTrue(next(c['notnull'] for c in self.db.columns('NewChild') if c['name']=='RefID'))
        self.db.execute("INSERT INTO NewChild VALUES (11,'test',2);")
        self.assertEqual(self.rows('SELECT ID,RefID FROM NewChild'),[(11,2)])
    def test_new_nullable_fk_to_populated_table_and_rollback_required_new(self):
        self.db.connection.executescript("""
        CREATE TABLE Parent (ID INT PRIMARY KEY);
        CREATE TABLE Child (ID INT PRIMARY KEY, Label TEXT UNIQUE);
        INSERT INTO Parent VALUES (1);
        INSERT INTO Child VALUES (11,'a'),(12,'b');
        """)
        before=self.snapshot()
        with self.assertRaisesRegex(LabError,'Cannot add a new required FK'):
            self.db.connect_fields('Parent','ID','Child','ParentID',kind='1:1',required=True)
        self.assertEqual(self.snapshot(),before)
        self.db.connect_fields('Parent','ID','Child','ParentID',kind='1:1',required=False)
        self.assertEqual(self.rows('SELECT ID,Label,ParentID FROM Child ORDER BY ID'),[(11,'a',None),(12,'b',None)])
        self.assertEqual(self.db.logical_type('Child','ParentID'),'INT')
        self.assertTrue(self.db.is_unique_field('Child','ParentID'))
    def test_shared_pk_preserves_unrelated_unique_constraint(self):
        self.db.connection.executescript("""
        CREATE TABLE Parent(ID INT PRIMARY KEY);
        CREATE TABLE Child(ID INT PRIMARY KEY, Label TEXT UNIQUE);
        INSERT INTO Parent VALUES (1),(2);
        INSERT INTO Child VALUES (1,'a');
        """)
        self.db.one_to_one('Parent','Child')
        self.assertTrue(self.db.is_unique_field('Child','Label'))
        self.assertEqual(self.db.links()[0]['kind'],'1:1')
        with self.assertRaisesRegex(LabError,'UNIQUE constraint failed'):
            self.db.execute("INSERT INTO Child VALUES (2,'a');")
        with self.assertRaisesRegex(LabError,'FOREIGN KEY constraint failed'):
            self.db.execute("INSERT INTO Child VALUES (99,'b');")
    def test_identity_high_watermark_and_explicit_trigger_preserved(self):
        self.db.create_table('Parent',[Column('ID','INT',True)])
        self.db.create_table('Child',[Column('ID','INT',True,auto=True),Column('RefID','INT')])
        self.db.execute('INSERT INTO Parent VALUES (1),(2);')
        self.db.execute('INSERT INTO Child(RefID) VALUES (1);')
        self.db.connection.executescript('UPDATE sqlite_sequence SET seq=50 WHERE name="Child";')
        self.db.connect_fields('Parent','ID','Child','RefID',kind='1:1')
        self.db.execute('INSERT INTO Child(RefID) VALUES (2);')
        self.assertEqual(self.rows('SELECT ID,RefID FROM Child ORDER BY ID'),[(1,1),(51,2)])
        self.assertEqual(self.db.identity_settings('Child')['column_name'],'ID')
    def test_existing_unique_fk_is_recognized_even_without_internal_metadata(self):
        self.db.connection.executescript("""
        CREATE TABLE Parent(ID INT PRIMARY KEY);
        CREATE TABLE Child(ID INT PRIMARY KEY, RefID INT NOT NULL UNIQUE REFERENCES Parent(ID));
        """)
        self.assertEqual(self.db.links()[0]['kind'],'1:1')
    def test_transaction_failure_rolls_back_and_restores_flags(self):
        _seed_schema(self.db)
        before=self.snapshot();schema=self.rows('SELECT name,sql FROM sqlite_master ORDER BY name')
        # Force an error after the table has already been rebuilt inside TX,
        # so rollback must restore schema, triggers, inbound references, data.
        import one_to_one_migration
        real=one_to_one_migration._rows_equal
        with patch.object(one_to_one_migration,'_rows_equal',return_value=False):
            with self.assertRaisesRegex(LabError,'Copied rows do not match'):
                self.db.connect_fields('Parent','ID','Child','ParentID',kind='1:1',required=True)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.rows('SELECT name,sql FROM sqlite_master ORDER BY name'),schema)
        self.assertEqual(self.db.connection.execute('PRAGMA foreign_keys').fetchone()[0],1)
        self.assertEqual(self.db.connection.execute('PRAGMA legacy_alter_table').fetchone()[0],0)
        self.assertFalse(self.db.connection.in_transaction)
    def test_export_retains_simple_unique_fk_and_composite_constraints(self):
        self.db.connection.executescript("""
        CREATE TABLE Parent(ID INT PRIMARY KEY NOT NULL);
        CREATE TABLE Child(ID INT PRIMARY KEY NOT NULL, RefID INT NOT NULL UNIQUE);
        INSERT INTO Parent VALUES (1);
        INSERT INTO Child VALUES (11,1);
        """)
        self.db.connect_fields('Parent','ID','Child','RefID',kind='1:1',required=True)
        sql=make_script(self.db,['Parent','Child'],'both','2022','Demo')
        self.assertIn('UNIQUE ([RefID])',sql)
        self.assertIn('FOREIGN KEY ([RefID]) REFERENCES [dbo].[Parent] ([ID])',sql)

try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from qt_test_support import MainWindow
    from dialogs import RelationshipWizard
    HAS_QT=True
except ImportError:
    HAS_QT=False

@unittest.skipUnless(HAS_QT,'PySide6 required')
class VisualUniqueFkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
    def test_unique_fk_drag_wizard_selects_correct_field_and_finishes(self):
        with tempfile.TemporaryDirectory() as folder:
            db=LabDatabase(Path(folder)/'visual.db')
            db.connection.executescript("""
            CREATE TABLE Parent(ID INT PRIMARY KEY);
            CREATE TABLE Child(OwnID INT PRIMARY KEY, ParentID INT NOT NULL UNIQUE);
            INSERT INTO Parent VALUES(1);
            INSERT INTO Child VALUES(11,1);
            """)
            win=MainWindow()
            win.load_database(db.path);db.close();win.show();self.app.processEvents()
            try:
                wizard=RelationshipWizard(win.db,'fa',win.refresh_all,win,source_table='Parent',target_table='Child',source_field='ID',target_field='ParentID')
                wizard.show();self.app.processEvents()
                self.assertEqual(wizard.kind.currentData(),'1:1')
                self.assertEqual(wizard.child_field.currentText(),'ParentID')
                wizard.next();self.app.processEvents()
                self.assertIn('UNIQUE FK',wizard.mapping_hint.text())
                self.assertIn('کلید اصلی',wizard.mapping_hint.text())
                self.assertTrue(wizard.required.isChecked())
                self.assertFalse(wizard.required.isEnabled())
                with patch('dialogs.info'),patch('dialogs.error') as err:
                    QTest.mouseClick(wizard.button(wizard.WizardButton.FinishButton),Qt.MouseButton.LeftButton)
                    self.app.processEvents()
                    err.assert_not_called()
                self.assertEqual(wizard.result(),1)
                self.assertEqual(win.db.primary_key('Child')['name'],'OwnID')
                self.assertEqual([(edge.kind,edge.fk) for edge in win.diagram.edges], [('1:1','ParentID')])
            finally:
                win.close();self.app.processEvents()
    def test_wizard_supports_new_fk_in_one_to_one_mode(self):
        with tempfile.TemporaryDirectory() as folder:
            db=LabDatabase(Path(folder)/'visual.db')
            db.create_table('Parent',[Column('ID','INT',True)])
            db.create_table('Child',[Column('OwnID','INT',True)])
            wizard=RelationshipWizard(db,'en',lambda:None,source_table='Parent',target_table='Child',initial_kind='1:1')
            wizard.child_field.setCurrentText(wizard.CREATE_NEW)
            wizard.fk.setText('ParentID')
            self.assertEqual(wizard.child_field.currentText(),wizard.CREATE_NEW)
            with patch('dialogs.info'),patch('dialogs.error') as err:
                wizard.accept()
                err.assert_not_called()
            self.assertTrue(db.is_unique_field('Child','ParentID'))
            self.assertEqual(db.primary_key('Child')['name'],'OwnID')
            db.close()

if __name__=='__main__':unittest.main()

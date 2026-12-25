"""Regression cases for the 0.8.9 table-records screen."""
import os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from core import LabDatabase, LabError, Column
from model_ext import editable_records, delete_records
try:
    from PySide6.QtCore import Qt, QItemSelectionModel
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QLineEdit
    from record_grid import RecordGrid
    from qt_test_support import MainWindow
    HAS_QT = True
except ImportError:
    HAS_QT = False


class BatchDeletionTests(unittest.TestCase):
    def test_fk_failure_rolls_back_whole_batch(self):
        with tempfile.TemporaryDirectory() as temp:
            db = LabDatabase(Path(temp) / 'records.db')
            try:
                db.connection.executescript('CREATE TABLE parent (id INTEGER PRIMARY KEY);'
                    'CREATE TABLE child (pid INTEGER NOT NULL REFERENCES parent(id));'
                    'INSERT INTO parent VALUES (1),(2); INSERT INTO child VALUES (2);')
                locators = editable_records(db, 'parent')[2]
                with self.assertRaises(LabError):
                    delete_records(db, 'parent', locators)
                self.assertEqual(editable_records(db, 'parent')[1], [(1,), (2,)])
                self.assertEqual(delete_records(db,'parent',locators[:1]),1)
            finally:
                db.close()


@unittest.skipUnless(HAS_QT,'PySide6 required')
class RecordGridDeletionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.window = MainWindow()
        self.window.db = LabDatabase(Path(self.temp.name) / 'records.db')
        db = self.window.db
        db.create_table('sample', [Column('id','INT',True,True,True),Column('label','NVARCHAR(50)')])
        with db.connection:
            db.connection.executemany('INSERT INTO sample (label) VALUES (?)', [(f'name {n}',) for n in range(1,504)])
        self.window.show()
        self.window.show_data('sample')
        self.page = self.window.data_tabs['sample']
        self.grid = self.page.findChild(RecordGrid,'dataGrid')
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.app.processEvents()
        self.temp.cleanup()

    def visible_ids(self):
        return [loc['original']['id'] for loc in self.page._row_locators]

    def count_db(self):
        return self.window.db.connection.execute('SELECT COUNT(*) FROM sample').fetchone()[0]

    def select(self,*positions):
        self.grid.clearSelection()
        for row,col in positions:
            self.grid.selectionModel().select(self.grid.model().index(row,col),QItemSelectionModel.SelectionFlag.Select)

    def test_delete_key_removes_row_without_refilling_500_boundary(self):
        self.grid.setCurrentCell(499,0)
        self.grid.setFocus()
        with patch('app.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
            QTest.keyClick(self.grid,Qt.Key.Key_Delete)
        self.assertEqual(self.count_db(),502)
        self.assertEqual(len(self.visible_ids()),499)
        self.assertNotIn(500,self.visible_ids())
        self.assertNotIn(501,self.visible_ids())
        self.assertEqual(self.grid.rowCount(),500) # 499 actual + the NEW entry row
        self.page.findChild(QPushButton,'showMoreRecordsButton').click()
        self.assertIn(501,self.visible_ids())
        self.assertEqual(len(self.visible_ids()),502)

    def test_right_click_preserves_selected_rows_then_deletes_unique_records(self):
        self.select((1,0),(1,1),(3,0),(4,1))
        want=[1,3,4]
        pos=self.grid.visualRect(self.grid.model().index(3,1)).center()
        QTest.mouseClick(self.grid.viewport(),Qt.MouseButton.RightButton,pos=pos)
        self.assertEqual(self.grid.selected_record_rows(500),want)
        class Menu:
            def __init__(self,parent):
                self.actions=[]
            def addAction(self,label,callback):
                a=type('TestAction',(),{'setEnabled':lambda self, enabled:setattr(self,'enabled',enabled)})()
                self.actions.append((callback,a))
                return a
            def exec(self,pos):
                callback,a=self.actions[-1]
                assert a.enabled
                callback()
        with patch('app.QMenu',Menu), patch('app.QMessageBox.question',return_value=QMessageBox.StandardButton.Yes) as confirm:
            self.window.data_grid_menu('sample',pos)
        self.assertEqual(confirm.call_count,1)
        self.assertEqual(self.count_db(),500)
        self.assertTrue(set((2,4,5)).isdisjoint(self.visible_ids()))

    def test_new_row_is_not_delete_target(self):
        self.grid.setCurrentCell(500,1)
        with patch('app.QMessageBox.question') as confirm:
            QTest.keyClick(self.grid,Qt.Key.Key_Delete)
        confirm.assert_not_called()
        self.assertEqual(self.count_db(),503)

    def test_delete_in_cell_editor_does_not_remove_record(self):
        self.grid.setCurrentCell(0,1)
        self.grid.editItem(self.grid.item(0,1))
        self.app.processEvents()
        editor = self.grid.findChild(QLineEdit)
        self.assertIsNotNone(editor)
        editor.setCursorPosition(0)
        with patch('app.QMessageBox.question') as confirm:
            QTest.keyClick(editor,Qt.Key.Key_Delete)
        confirm.assert_not_called()
        self.assertEqual(self.count_db(),503)
        self.assertEqual(editor.text(),'ame 1')
        QTest.keyClick(editor,Qt.Key.Key_Escape)

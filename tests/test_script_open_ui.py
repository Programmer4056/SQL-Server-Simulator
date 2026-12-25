"""Ctrl+O previews and F5 runs the project's .sql entry point."""
import os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from core import LabDatabase, Column
from model_ext import insert_data
from sqlserver_export import export_script
from sql_script_loader import read_sql_script
try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from qt_test_support import MainWindow
    HAS_QT=True
except ImportError:
    HAS_QT=False

@unittest.skipUnless(HAS_QT,'PySide6 required')
class ScriptOpenFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.window=MainWindow()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.app.processEvents()
        self.temp.cleanup()

    def open_from_file_dialog(self,path):
        with patch('app.QFileDialog.getOpenFileName',return_value=(str(path),'')) as dialog, \
             patch.object(self.window,'execute_sql') as not_run:
            self.window.open_dialog()
        not_run.assert_not_called()
        self.assertIn('*.sql',dialog.call_args.args[3])
        self.assertIs(self.window.tabs.currentWidget(),self.window.query_page)
        self.assertIsNone(self.window.db)

    def test_external_tsql_is_previewed_and_executes_with_f5(self):
        script=ROOT/'examples'/'import_external_school.sql'
        self.open_from_file_dialog(script)
        self.assertIn('CREATE DATABASE [School_Import_Demo]',self.window.editor.toPlainText())
        self.assertFalse((self.root/'School_Import_Demo.db').exists())
        with patch('app.APP_FOLDER',self.root):
            QTest.keyClick(self.window.editor,Qt.Key.Key_F5)
        self.assertIsNotNone(self.window.db)
        self.assertEqual(self.window.db.path.resolve(),(self.root/'School_Import_Demo.db').resolve())
        self.assertEqual(self.window.results.item(0,1).text(),'مهندسی کامپیوتر')
        self.assertEqual(self.window.db.check_integrity(),[])

    def test_export_is_previewed_then_restored_to_named_new_database(self):
        source=LabDatabase(self.root/'Original.db')
        source.create_table('Student',[Column('ID','INT',True,auto=True),Column('Name','NVARCHAR(50)')])
        insert_data(source,'Student',{'Name':'علی'})
        path=self.root/'backup.sql'
        export_script(source,path,['Student'],'both','2022','Original')
        source.close()
        self.open_from_file_dialog(path)
        self.assertIn('SET IDENTITY_INSERT',self.window.editor.toPlainText())
        dest=self.root/'Original_Restored.db'
        self.assertFalse(dest.exists())
        with patch('app.APP_FOLDER',self.root), patch('app.QFileDialog.getSaveFileName',return_value=(str(dest),'')) as dialog:
            QTest.keyClick(self.window.editor,Qt.Key.Key_F5)
        self.assertEqual(Path(dialog.call_args.args[2]).resolve(),dest.resolve())
        self.assertIsNotNone(self.window.db)
        self.assertEqual(self.window.db.path.resolve(),dest.resolve())
        self.assertEqual(self.window.db.connection.execute('SELECT Name FROM Student').fetchone()[0],'علی')

    def test_unchanged_script_preview_save_and_f5_preserve_crlf_and_cr(self):
        source=LabDatabase(self.root/'LineSource.db')
        values=['LF\nGO','CRLF\r\nGO','CR\rGO',"متن ' دقیق\r\nخط\nسطر\rپایان"]
        try:
            source.create_table('Notes',[Column('ID','INT',True),Column('Body','NVARCHAR(MAX)')])
            for index,value in enumerate(values,1):insert_data(source,'Notes',{'ID':index,'Body':value})
            path=self.root/'linebackup.sql'
            export_script(source,path,['Notes'],'both','2022','LineSource')
        finally:source.close()
        exact=read_sql_script(path)
        self.open_from_file_dialog(path)
        # Qt display normalizes CR/CRLF, but unchanged full-document operations
        # use exact original SQL text rather than silently altering literals.
        self.assertIn('CRLF\r\nGO',exact)
        self.assertNotEqual(self.window.editor.toPlainText(),exact)
        saved=self.root/'linebackup_copy.sql'
        with patch('app.QFileDialog.getSaveFileName',return_value=(str(saved),'SQL scripts (*.sql)')):
            self.assertTrue(self.window.save_query_as())
        self.assertEqual(read_sql_script(saved),exact)
        dest=self.root/'LineRestored.db'
        with patch('app.APP_FOLDER',self.root),patch('app.QFileDialog.getSaveFileName',return_value=(str(dest),'')),patch('app.error') as failure:
            QTest.keyClick(self.window.editor,Qt.Key.Key_F5)
            failure.assert_not_called()
        self.assertIsNotNone(self.window.db)
        self.assertEqual([row[0] for row in self.window.db.connection.execute('SELECT Body FROM Notes ORDER BY ID')],values)

    def test_open_database_unchanged(self):
        original=self.root/'binary.db'
        source=LabDatabase(original)
        source.create_table('Student',[Column('ID','INT',True)])
        source.close()
        with patch('app.QFileDialog.getOpenFileName',return_value=(str(original),'')):
            self.window.open_dialog()
        self.assertEqual(self.window.db.tables(),['Student'])

"""Regression cases for revised v0.8.10, through the actual Qt entry points."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from core import LabDatabase, Column
from compatibility_guide import guide_html

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QTextCursor
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox
    from qt_test_support import MainWindow
    HAS_QT=True
except ImportError:
    HAS_QT=False

class GuideTests(unittest.TestCase):
    def test_bilingual_guide_explains_real_limits(self):
        for lang in ('en','fa'):
            html=guide_html(lang)
            for label in ('SQLite','SQL Server','TOP','LIMIT','CREATE USER','GRANT','DENY','.bak','F5'):
                self.assertIn(label,html)
            self.assertIn('shared active database' if lang=='en' else 'پایگاه داده فعال مشترک',html)

@unittest.skipUnless(HAS_QT,'PySide6 required for GUI tests')
class QueryTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.window=MainWindow()
        self.window.db=LabDatabase(self.root/'sample.db')
        self.window.db.create_table('Student',[Column('ID','INT',True),Column('Name','NVARCHAR(50)')])
        self.window._set_editor_databases(self.window.db)
        self.window.refresh_all()
        self.window.activate_main_tab(self.window.query_page)
        self.window.show()
        self.window.activateWindow()
        self.app.processEvents()

    def tearDown(self):
        with patch('app.QMessageBox.question',return_value=QMessageBox.StandardButton.No):
            self.window.close()
            self.app.processEvents()
        self.temp.cleanup()

    def run_f5(self,expected):
        self.window.editor.setFocus()
        self.app.processEvents()
        QTest.keyClick(self.window.editor,Qt.Key.Key_F5)
        self.app.processEvents()
        actual=self.window.results.item(0,0)
        self.assertIsNotNone(actual)
        self.assertEqual(actual.text(),str(expected))

    def test_independent_new_query_tabs_selected_text_and_results(self):
        first=self.window.editor
        first.setPlainText('SELECT 41;')
        self.run_f5(41)
        self.window.new_query_button.click()
        second=self.window.editor
        self.assertIsNot(first,second)
        self.assertEqual(second.toPlainText(),'')
        self.assertEqual(self.window.results.rowCount(),0)
        second.setPlainText('SELECT 59;\nSELECT 101;')
        cursor=second.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        cursor.movePosition(QTextCursor.MoveOperation.EndOfLine,QTextCursor.MoveMode.KeepAnchor)
        second.setTextCursor(cursor)
        self.run_f5(59)
        self.window.query_tabs.setCurrentWidget(first)
        self.assertEqual(first.toPlainText(),'SELECT 41;')
        self.assertEqual(self.window.results.item(0,0).text(),'41')
        self.window.query_tabs.setCurrentWidget(second)
        self.assertEqual(second.toPlainText(),'SELECT 59;\nSELECT 101;')
        self.assertEqual(self.window.results.item(0,0).text(),'59')
        cursor=second.textCursor();cursor.clearSelection();second.setTextCursor(cursor)
        self.run_f5(101)
        self.assertIs(first.db,self.window.db)
        self.assertIs(second.db,self.window.db)

    def test_open_sql_preserves_previous_document_and_save_is_atomic(self):
        first=self.window.editor
        first.setPlainText('SELECT 1;')
        first.document().setModified(True)
        path=self.root/'سوال.sql'
        path.write_text("SELECT 'علی';",encoding='utf-8')
        original=path.read_bytes()
        with patch('app.QFileDialog.getOpenFileName',return_value=(str(path),'')):
            self.window.open_sql_file()
        second=self.window.editor
        self.assertIsNot(first,second)
        self.assertEqual(first.toPlainText(),'SELECT 1;')
        self.assertTrue(first.document().isModified())
        self.assertEqual(path.read_bytes(),original)
        second.setPlainText("SELECT 'محمد';")
        second.document().setModified(True)
        self.assertTrue(self.window.save_query())
        self.assertEqual(path.read_text(encoding='utf-8'),"SELECT 'محمد';")
        self.assertFalse(second.document().isModified())
        copy=self.root/'copy.sql'
        with patch('app.QFileDialog.getSaveFileName',return_value=(str(copy),'SQL scripts (*.sql)')):
            self.assertTrue(self.window.save_query_as())
        self.assertEqual(copy.read_bytes(),path.read_bytes())
        self.assertEqual(second.query_path.resolve(),copy.resolve())
        self.window.query_tabs.setCurrentWidget(first)
        with patch('app.QMessageBox.warning') as warn,patch('app.QFileDialog.getSaveFileName',return_value=(str(copy),'SQL scripts (*.sql)')):
            self.assertFalse(self.window.save_query())
        warn.assert_called_once()
        self.assertEqual(copy.read_bytes(),path.read_bytes())

    def test_unsaved_close_cancel_save_discard(self):
        first=self.window.editor
        self.window.new_query()
        second=self.window.editor
        second.insertPlainText('SELECT 123;')
        idx=self.window.query_tabs.indexOf(second)
        self.assertTrue(second.document().isModified())
        self.assertIn('*',self.window.query_tabs.tabText(idx))
        with patch('app.QMessageBox.question',return_value=QMessageBox.StandardButton.Cancel):
            self.window.close_query_tab(idx)
        self.assertIs(self.window.editor,second)
        target=self.root/'saved.sql'
        with patch('app.QMessageBox.question',return_value=QMessageBox.StandardButton.Yes),patch('app.QFileDialog.getSaveFileName',return_value=(str(target),'')):
            self.window.close_query_tab(idx)
        self.assertEqual(target.read_text(encoding='utf-8'),'SELECT 123;')
        self.assertIs(self.window.editor,first)
        self.window.close_query_tab(0)
        self.assertEqual(self.window.query_tabs.count(),1)
        self.assertIsNotNone(self.window.editor)

    def test_open_export_and_module_create_new_document(self):
        first=self.window.editor
        first.setPlainText('SELECT 123;')
        self.window.open_export_in_editor('SELECT 456;')
        self.assertEqual(self.window.editor.toPlainText(),'SELECT 456;')
        self.assertEqual(first.toPlainText(),'SELECT 123;')
        self.window.open_module('function','Example')
        self.assertIn('dbo.Example',self.window.editor.toPlainText())
        self.assertEqual(self.window.query_tabs.count(),3)

    def test_db_context_changes_and_zoom_only_applies_to_active_tab(self):
        first=self.window.editor
        first.zoom_reset_text()
        self.assertLess(first.font_point_size,first.MAX_FONT)
        self.window.new_query()
        second=self.window.editor
        self.window.query_zoom_in_button.click()
        self.assertEqual(second.font_point_size,first.font_point_size+1)
        self.window.query_tabs.setCurrentWidget(first)
        self.assertEqual(self.window.query_zoom_percent.text(),f'{round(first.font_point_size/first.DEFAULT_FONT*100)}%')
        self.window.close_database()
        self.assertIsNone(first.db)
        self.assertIsNone(second.db)
        self.assertIn(self.window.text('no_db'),self.window.query_context_label.text())

@unittest.skipUnless(HAS_QT,'PySide6 required for GUI tests')
class DiagramExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_export_scene_not_viewport_includes_all_fields_and_vector_pdf(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            window=MainWindow()
            db=LabDatabase(root/'diagram.db')
            window.db=db
            try:
                db.create_table('Very_Long_Table_Name_For_Testing', [
                    Column('ID','INT',True)]+[Column(f'Long_Field_Name_{i:02}','NVARCHAR(100)') for i in range(1,21)])
                db.create_table('FarAway',[Column('ID','INT',True)])
                db.save_position('FarAway',2400,600)
                window._set_editor_databases(db)
                window.refresh_all()
                window.activate_main_tab(window.diagram_page)
                window.show();self.app.processEvents()
                diagram=window.diagram
                node=diagram.nodes['Very_Long_Table_Name_For_Testing']
                self.assertEqual(len(node._column_tips),21)
                self.assertGreater(node.rect().width(),254)
                self.assertLess(node.column_y('Long_Field_Name_20'),node.rect().height())
                diagram.fit_diagram()
                self.assertLess(diagram.zoom_level(),1.0)
                bounds=diagram._export_bounds()
                png=root/'diagram.png'
                with patch('app.QFileDialog.getSaveFileName',return_value=(str(png),'PNG Image (*.png)')),patch('app.info'):
                    window.diagram_export_button.click()
                image=QImage(str(png))
                self.assertFalse(image.isNull())
                self.assertGreaterEqual(image.width(),bounds.width()*2)
                self.assertGreaterEqual(image.height(),bounds.height()*2)
                pdf=root/'diagram.pdf'
                with patch('app.QFileDialog.getSaveFileName',return_value=(str(pdf),'PDF Document (*.pdf)')),patch('app.info'):
                    window.diagram_export_button.click()
                self.assertTrue(pdf.read_bytes().startswith(b'%PDF-'))
                self.assertGreater(pdf.stat().st_size,3000)
                # Independent of the export, focusing the diagram frees dock area,
                # and switching to the query editor restores the original docks.
                window.show_all_panels()
                window.diagram_focus_button.click()
                self.assertTrue(window.leftdock.isHidden())
                self.assertTrue(window.bottomdock.isHidden())
                window.activate_main_tab(window.query_page)
                self.assertFalse(window.leftdock.isHidden())
                self.assertFalse(window.bottomdock.isHidden())
            finally:
                window.close()
                self.app.processEvents()

if __name__=='__main__':unittest.main()

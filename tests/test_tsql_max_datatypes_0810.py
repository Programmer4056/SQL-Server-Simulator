"""Reproduce the pasted bookstore Authors DDL and check MAX-length round trips."""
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
from tsql_compat import run_script
from sqlserver_export import make_script
from script_restore import restore_simulator_script

AUTHORS="""CREATE TABLE Authors (AuthorID INT PRIMARY KEY, FirstName NVARCHAR(50),
LastName NVARCHAR(50), Nationality NVARCHAR(100), BirthDate DATE, Biography NVARCHAR(MAX));"""

class MaxDataTypeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.db=LabDatabase(self.root/'Bookstore.db')

    def tearDown(self):
        self.db.close();self.temp.cleanup()

    def run_sql(self,sql):
        return run_script(self.db,sql,self.root)

    def test_exact_bookstore_authors_ddl_and_long_unicode(self):
        self.run_sql(AUTHORS)
        cols={c['name']:c for c in self.db.columns('Authors')}
        self.assertEqual(list(cols),['AuthorID','FirstName','LastName','Nationality','BirthDate','Biography'])
        self.assertEqual(self.db.logical_type('Authors','Biography'),'NVARCHAR(MAX)')
        self.assertEqual(cols['Biography']['type'],'TEXT')
        self.assertEqual(self.db.logical_type('Authors','BirthDate'),'DATE')
        self.assertEqual(self.db.logical_type('Authors','FirstName'),'NVARCHAR(50)')
        self.assertTrue(cols['AuthorID']['pk'])
        biography='زندگی‌نامه نویسنده ' * 500
        self.db.connection.execute('INSERT INTO Authors VALUES (?, ?, ?, ?, ?, ?)',
                                   (1,'علی','نویسنده','Iran','1970-01-01',biography))
        self.db.connection.commit()
        self.assertEqual(self.run_sql('SELECT Biography FROM Authors;').rows,[(biography,)])
        self.assertEqual(self.run_sql('SELECT MAX(AuthorID) FROM Authors;').rows,[(1,)])

    def test_max_types_unqualified_qualified_and_case_spacing(self):
        for name,ddl,typ,storage in (
              ('Notes','CREATE TABLE Notes (ID INT PRIMARY KEY, Body VARCHAR(MAX));','VARCHAR(MAX)','TEXT'),
              ('Files','CREATE TABLE Files (ID INT PRIMARY KEY, Body VARBINARY(MAX));','VARBINARY(MAX)','BLOB'),
              ('Books','CREATE TABLE [dbo].Books (ID INT PRIMARY KEY, Body [nvarchar] ( max ));','NVARCHAR(MAX)','TEXT')):
            with self.subTest(name=name):
                self.run_sql(ddl)
                self.assertEqual(self.db.logical_type(name,'Body'),typ)
                self.assertEqual(self.db.columns(name)[1]['type'],storage)

    def test_schema_and_data_round_trip_for_all_three_max_types(self):
        self.run_sql(AUTHORS)
        self.run_sql('CREATE TABLE Notes (ID INT PRIMARY KEY, Body VARCHAR(MAX));')
        self.run_sql('CREATE TABLE Files (ID INT PRIMARY KEY, Body VARBINARY(MAX));')
        unicode_text='زندگی‌نامه فارسی ۱۲۳ ' * 600
        text='Bookstore note.'*1000
        data=bytes(range(256))*50
        self.db.connection.execute('INSERT INTO Authors (AuthorID,Biography) VALUES (?,?)',(1,unicode_text))
        self.db.connection.execute('INSERT INTO Notes VALUES (?,?)',(1,text))
        self.db.connection.execute('INSERT INTO Files VALUES (?,?)',(1,data))
        self.db.connection.commit()
        sql=make_script(self.db,['Authors','Notes','Files'],'both','2022','Bookstore')
        for typ in ('NVARCHAR(MAX)','VARCHAR(MAX)','VARBINARY(MAX)'):self.assertIn(typ,sql)
        restored=restore_simulator_script(sql,self.root/'restored.db')
        try:
            self.assertEqual(restored.logical_type('Authors','Biography'),'NVARCHAR(MAX)')
            self.assertEqual(restored.logical_type('Notes','Body'),'VARCHAR(MAX)')
            self.assertEqual(restored.logical_type('Files','Body'),'VARBINARY(MAX)')
            self.assertEqual(restored.connection.execute('SELECT Biography FROM Authors').fetchone()[0],unicode_text)
            self.assertEqual(restored.connection.execute('SELECT Body FROM Notes').fetchone()[0],text)
            self.assertEqual(restored.connection.execute('SELECT Body FROM Files').fetchone()[0],data)
        finally:restored.close()

    def test_invalid_max_declarations_and_primary_key_rejected(self):
        for typ in ('CHAR(MAX)','NCHAR(MAX)','BINARY(MAX)','INT(MAX)'):
            with self.subTest(typ=typ),self.assertRaises(LabError):
                self.run_sql(f'CREATE TABLE Invalid (ID INT PRIMARY KEY, Body {typ});')
            self.assertNotIn('Invalid',self.db.tables())
        with self.assertRaisesRegex(LabError,'primary key'):
            self.run_sql('CREATE TABLE InvalidPK (Body NVARCHAR(MAX) PRIMARY KEY);')
        self.assertNotIn('InvalidPK',self.db.tables())

    def test_computed_column_query_can_work_but_export_refuses_silent_loss(self):
        self.run_sql('CREATE TABLE SaleItems (ID INT PRIMARY KEY, Quantity INT, SaleUnitPrice DECIMAL(10,2), LineDiscount DECIMAL(10,2), LineAmount AS (Quantity * SaleUnitPrice - LineDiscount));')
        self.run_sql('INSERT INTO SaleItems (ID,Quantity,SaleUnitPrice,LineDiscount) VALUES (1,3,10,2);')
        self.assertEqual(self.run_sql('SELECT LineAmount FROM SaleItems;').rows,[(28,)])
        self.run_sql('CREATE VIEW vSaleItems AS SELECT ID,LineAmount FROM SaleItems;')
        self.assertEqual(self.run_sql('SELECT * FROM vSaleItems;').rows,[(1,28)])
        self.assertNotIn('LineAmount',[c['name'] for c in self.db.columns('SaleItems')])
        with self.assertRaisesRegex(LabError,'computed/generated'):
            make_script(self.db,['SaleItems'],'both')
        self.assertEqual(self.run_sql('SELECT LineAmount FROM SaleItems;').rows,[(28,)])

try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from qt_test_support import MainWindow
    HAS_QT=True
except ImportError:
    HAS_QT=False

@unittest.skipUnless(HAS_QT,'PySide6 required')
class MaxDataTypeUiTests(unittest.TestCase):
    def test_exact_authors_sql_via_new_query_f5(self):
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            window=MainWindow()
            try:
                window.db=LabDatabase(Path(folder)/'Bookstore.db')
                window._set_editor_databases(window.db)
                window.new_query()
                window.editor.setPlainText(AUTHORS)
                window.show();window.activateWindow();window.editor.setFocus();app.processEvents()
                with patch('app.error') as failure:
                    QTest.keyClick(window.editor,Qt.Key.Key_F5)
                    app.processEvents()
                    failure.assert_not_called()
                self.assertEqual(window.db.logical_type('Authors','Biography'),'NVARCHAR(MAX)')
                self.assertIn('Created Authors',window.messages.toPlainText())
                self.assertIn('Authors',window.diagram.nodes)
            finally:window.close();app.processEvents()

if __name__=='__main__':unittest.main()

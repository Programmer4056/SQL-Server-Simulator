"""Aggregate and T-SQL SELECT TOP regression cases for revised v0.8.10."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from core import LabDatabase,Column,LabError
from tsql_compat import run_script
from tsql_select import translate_select_top

class AggregateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.db=LabDatabase(self.root/'AggregateLab.db')
        self.db.create_table('Sales',[Column('ID','INT',True),Column('Category','NVARCHAR(50)'),Column('Amount','DECIMAL(10,2)')])
        self.db.connection.executemany('INSERT INTO Sales VALUES (?,?,?)',
                    [(1,'A',10),(2,'A',20),(3,'B',30),(4,'B',None),(5,'A',20)])
        self.db.connection.commit()

    def tearDown(self):
        self.db.close();self.temp.cleanup()

    def query(self,sql):
        return run_script(self.db,sql,self.root)

    def test_all_basic_aggregates_and_null_semantics(self):
        row=self.query('SELECT MAX(Amount),MIN(Amount),SUM(Amount),AVG(Amount),COUNT(Amount),COUNT(*) FROM Sales;').rows
        self.assertEqual(row,[(30,10,80,20.0,4,5)])
        self.assertEqual(self.query('SELECT MAX(Amount),MIN(Amount),SUM(Amount),AVG(Amount),COUNT(Amount) FROM Sales WHERE 1=0;').rows,
                         [(None,None,None,None,0)])

    def test_aggregate_aliases_and_all_common_dbo_identifiers(self):
        for table in ('Sales','dbo.Sales','dbo.[Sales]','[dbo].[Sales]','[dbo].Sales'):
            with self.subTest(table=table):
                result=self.query(f'SELECT MAX([Amount]) AS [Maximum Value] FROM {table};')
                self.assertEqual(result.columns,['Maximum Value'])
                self.assertEqual(result.rows,[(30,)])

    def test_group_by_having_aggregates_and_subquery(self):
        result=self.query('SELECT Category,MAX(Amount) AS MaxValue FROM Sales GROUP BY Category HAVING MAX(Amount)>=20 ORDER BY Category;')
        self.assertEqual(result.rows,[('A',20),('B',30)])
        self.assertEqual(self.query('SELECT MAX(MaxValue) FROM (SELECT MAX(Amount) AS MaxValue FROM Sales GROUP BY Category) AS q;').rows,[(30,)])
        self.assertEqual(self.query('SELECT ID FROM Sales WHERE Amount=(SELECT MAX(Amount) FROM Sales);').rows,[(3,)])

    def test_top_and_aggregate_queries(self):
        self.assertEqual(self.query('SELECT TOP 1 Category, MAX(Amount) FROM Sales GROUP BY Category ORDER BY MAX(Amount) DESC;').rows,[('B',30)])
        self.assertEqual(self.query('SELECT TOP (1) MAX(Amount) FROM [dbo].Sales;').rows,[(30,)])
        self.assertEqual(self.query('SELECT DISTINCT TOP (2) Amount FROM Sales ORDER BY Amount DESC;').rows,[(30,),(20,)])
        self.assertEqual(self.query('SELECT TOP 0 Amount FROM Sales;').rows,[])
        self.assertEqual(self.query('SELECT ID FROM Sales WHERE Amount=(SELECT TOP 1 Amount FROM Sales ORDER BY Amount DESC);').rows,[(3,)])
        self.assertEqual(self.query('SELECT TOP 1 * FROM (SELECT TOP 2 Amount FROM Sales ORDER BY Amount DESC) AS sub ORDER BY Amount;').rows,[(20,)])
        self.assertEqual(self.query('SELECT TOP 1 ID FROM Sales ORDER BY ID DESC -- trailing comment').rows,[(5,)])

    def test_top_does_not_change_strings_comments_or_identifiers(self):
        sql="SELECT 'SELECT TOP 1 text' AS [TOP], 'O''Brien'; -- SELECT TOP 5"
        self.assertEqual(translate_select_top(sql),sql)
        self.assertEqual(self.query(sql).rows,[('SELECT TOP 1 text',"O'Brien")])
        self.assertEqual(self.query('SELECT TOP 2 ID FROM Sales /* TOP 8 */ ORDER BY ID;').rows,[(1,),(2,)])

    def test_unsupported_top_forms_error_not_silent(self):
        for sql in ('SELECT TOP 2 PERCENT Amount FROM Sales;',
                    'SELECT TOP 1 WITH TIES Amount FROM Sales;',
                    'SELECT TOP (@n) Amount FROM Sales;',
                    'SELECT TOP 1 Amount FROM Sales UNION SELECT Amount FROM Sales;',
                    'SELECT Amount FROM Sales UNION SELECT TOP 1 Amount FROM Sales;',
                    'SELECT TOP 1 Amount FROM Sales LIMIT 3;'):
            with self.subTest(sql=sql),self.assertRaises(LabError):
                self.query(sql)

try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from qt_test_support import MainWindow
    HAS_QT=True
except ImportError:
    HAS_QT=False

@unittest.skipUnless(HAS_QT,'PySide6 required')
class AggregateUiTests(unittest.TestCase):
    def test_new_query_f5_aggregates_on_real_grid(self):
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            window=MainWindow()
            try:
                window.db=LabDatabase(root/'Test.db')
                window.db.create_table('Student',[Column('ID','INT',True),Column('Grade','DECIMAL(4,2)')])
                window.db.connection.executemany('INSERT INTO Student VALUES (?,?)',[(1,11.5),(2,18.75),(3,15)])
                window.db.connection.commit()
                window._set_editor_databases(window.db)
                window.new_query()
                window.editor.setPlainText('SELECT MAX([Grade]) AS MaximumGrade FROM [dbo].Student;')
                window.show();window.activateWindow();window.editor.setFocus();app.processEvents()
                with patch('app.error') as failure:
                    QTest.keyClick(window.editor,Qt.Key.Key_F5)
                    app.processEvents()
                    failure.assert_not_called()
                self.assertEqual(window.results.horizontalHeaderItem(0).text(),'MaximumGrade')
                self.assertEqual(window.results.item(0,0).text(),'18.75')
            finally:
                window.close();app.processEvents()

if __name__=='__main__':unittest.main()

-- Educational aggregate and TOP examples for the revised v0.8.10 simulator.
-- Create this disposable database once. If it already exists, change both names.
-- Open this file for review. Select the setup below, press F5, then select and
-- run each individual SELECT with F5. The results panel shows the last result
-- of a whole multi-statement batch.
CREATE DATABASE [Aggregate_Lab];
GO
USE [Aggregate_Lab];
GO
CREATE TABLE [dbo].[Sales] (
    [ID] INT PRIMARY KEY,
    [Category] NVARCHAR(30),
    [Amount] DECIMAL(10,2)
);
GO
INSERT INTO [dbo].[Sales] VALUES
    (1, N'A', 10.00),
    (2, N'A', 20.00),
    (3, N'B', 30.00),
    (4, N'B', NULL),
    (5, N'A', 20.00);
GO

-- Run one statement at a time:
SELECT MAX([Amount]) AS MaximumAmount FROM [dbo].Sales;
GO
SELECT MIN(Amount) AS MinimumAmount, SUM(Amount) AS TotalAmount,
       AVG(Amount) AS AverageAmount, COUNT(Amount) AS NonNullCount,
       COUNT(*) AS RowCount
FROM Sales;
GO
SELECT Category, MAX(Amount) AS MaxAmount
FROM Sales GROUP BY Category HAVING MAX(Amount) >= 20 ORDER BY Category;
GO
SELECT TOP (1) Category, MAX(Amount) AS MaxAmount
FROM Sales GROUP BY Category ORDER BY MAX(Amount) DESC;
GO
SELECT ID, Amount FROM Sales
WHERE Amount=(SELECT MAX(Amount) FROM Sales);
GO

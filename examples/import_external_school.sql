-- A small external-style T-SQL example for the documented subset.
-- Open this file in the query editor; press F5 to create the database and run it.
USE [master];
GO
CREATE DATABASE [School_Import_Demo];
GO
USE [School_Import_Demo];
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
GO
CREATE TABLE [dbo].[Department] (
   [ID] [int] IDENTITY(1,1) NOT NULL,
   [Title] [nvarchar](80) NOT NULL,
   CONSTRAINT [PK_Department] PRIMARY KEY ([ID])
);
GO
CREATE TABLE [dbo].[Student] (
   [ID] [int] IDENTITY(1,1) NOT NULL,
   [DeptID] [int] NOT NULL,
   CONSTRAINT [PK_Student] PRIMARY KEY ([ID])
);
GO
ALTER TABLE [dbo].[Student] WITH CHECK ADD CONSTRAINT [FK_Student_Department]
   FOREIGN KEY ([DeptID]) REFERENCES [dbo].[Department] ([ID]);
GO
INSERT INTO [dbo].[Department] ([Title]) VALUES (N'مهندسی کامپیوتر');
INSERT INTO [dbo].[Student] ([DeptID]) VALUES (1);
GO
SELECT ID, Title FROM dbo.Department;
GO

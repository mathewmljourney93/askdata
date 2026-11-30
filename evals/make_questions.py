"""Generates evals/questions.json. Gold SQL is validated against the DB by the tests."""
import json
from pathlib import Path

A = [  # (question, gold sql, difficulty)
("How many customers are there?", "SELECT COUNT(*) FROM Customer", "easy"),
("How many tracks are in the catalogue?", "SELECT COUNT(*) FROM Track", "easy"),
("List all genre names.", "SELECT Name FROM Genre", "easy"),
("How many albums does the artist AC/DC have?", "SELECT COUNT(*) FROM Album a JOIN Artist ar ON a.ArtistId=ar.ArtistId WHERE ar.Name='AC/DC'", "easy"),
("What is the total revenue across all invoices?", "SELECT ROUND(SUM(Total),2) FROM Invoice", "easy"),
("How many invoices were issued in 2022?", "SELECT COUNT(*) FROM Invoice WHERE strftime('%Y',InvoiceDate)='2022'", "easy"),
("How many employees are there?", "SELECT COUNT(*) FROM Employee", "easy"),
("List the names of all media types.", "SELECT Name FROM MediaType", "easy"),
("How many customers are in Brazil?", "SELECT COUNT(*) FROM Customer WHERE Country='Brazil'", "easy"),
("What is the longest track by duration? Give its name.", "SELECT Name FROM Track ORDER BY Milliseconds DESC LIMIT 1", "easy"),
("What is the total revenue per billing country? Show country and revenue, top 5 by revenue.", "SELECT BillingCountry, ROUND(SUM(Total),2) AS revenue FROM Invoice GROUP BY BillingCountry ORDER BY revenue DESC LIMIT 5", "medium"),
("Which 5 artists have the most albums?", "SELECT ar.Name, COUNT(*) AS n FROM Artist ar JOIN Album a ON a.ArtistId=ar.ArtistId GROUP BY ar.ArtistId ORDER BY n DESC, ar.Name LIMIT 5", "medium"),
("How many tracks are there in each genre? Show genre name and count, ordered by count descending then name.", "SELECT g.Name, COUNT(*) AS n FROM Genre g JOIN Track t ON t.GenreId=g.GenreId GROUP BY g.GenreId ORDER BY n DESC, g.Name", "medium"),
("What is the average invoice total, rounded to 2 decimals?", "SELECT ROUND(AVG(Total),2) FROM Invoice", "easy"),
("Which customer has spent the most in total? Give first name, last name and total spent.", "SELECT c.FirstName, c.LastName, ROUND(SUM(i.Total),2) AS s FROM Customer c JOIN Invoice i ON i.CustomerId=c.CustomerId GROUP BY c.CustomerId ORDER BY s DESC LIMIT 1", "medium"),
("How many invoices were issued per year? Show year and count ordered by year.", "SELECT strftime('%Y',InvoiceDate) AS y, COUNT(*) FROM Invoice GROUP BY y ORDER BY y", "medium"),
("List the names of the tracks on the album 'Let There Be Rock'.", "SELECT t.Name FROM Track t JOIN Album a ON a.AlbumId=t.AlbumId WHERE a.Title='Let There Be Rock'", "medium"),
("Which genre generated the most revenue (sum of UnitPrice*Quantity on invoice lines)? Give the genre name.", "SELECT g.Name FROM InvoiceLine il JOIN Track t ON t.TrackId=il.TrackId JOIN Genre g ON g.GenreId=t.GenreId GROUP BY g.GenreId ORDER BY SUM(il.UnitPrice*il.Quantity) DESC LIMIT 1", "hard"),
("How many customers have never placed an invoice?", "SELECT COUNT(*) FROM Customer WHERE CustomerId NOT IN (SELECT CustomerId FROM Invoice)", "medium"),
("Who are the sales support agents (employees with the title 'Sales Support Agent')? List first and last names.", "SELECT FirstName, LastName FROM Employee WHERE Title='Sales Support Agent'", "easy"),
("Which employee manages the most direct reports? Give their first and last name.", "SELECT e.FirstName, e.LastName FROM Employee e JOIN Employee r ON r.ReportsTo=e.EmployeeId GROUP BY e.EmployeeId ORDER BY COUNT(*) DESC LIMIT 1", "hard"),
("How many customers does each support rep serve? Show the rep's first name and customer count, ordered by first name.", "SELECT e.FirstName, COUNT(*) FROM Employee e JOIN Customer c ON c.SupportRepId=e.EmployeeId GROUP BY e.EmployeeId ORDER BY e.FirstName", "medium"),
("What are the top 3 best-selling tracks by quantity sold? Show track name and quantity, ties broken by name.", "SELECT t.Name, SUM(il.Quantity) AS q FROM InvoiceLine il JOIN Track t ON t.TrackId=il.TrackId GROUP BY t.TrackId ORDER BY q DESC, t.Name LIMIT 3", "hard"),
("What is the average track length in seconds, rounded to the nearest whole number?", "SELECT ROUND(AVG(Milliseconds)/1000.0)  FROM Track", "easy"),
("How many playlists are there?", "SELECT COUNT(*) FROM Playlist", "easy"),
("Which playlist contains the most tracks? Give its name.", "SELECT p.Name FROM Playlist p JOIN PlaylistTrack pt ON pt.PlaylistId=p.PlaylistId GROUP BY p.PlaylistId ORDER BY COUNT(*) DESC, p.PlaylistId LIMIT 1", "hard"),
("How many distinct countries do customers come from?", "SELECT COUNT(DISTINCT Country) FROM Customer", "easy"),
("What was the total revenue in 2023?", "SELECT ROUND(SUM(Total),2) FROM Invoice WHERE strftime('%Y',InvoiceDate)='2023'", "medium"),
("Which artist has the most tracks sold overall (sum of quantity)? Give the artist name.", "SELECT ar.Name FROM InvoiceLine il JOIN Track t ON t.TrackId=il.TrackId JOIN Album a ON a.AlbumId=t.AlbumId JOIN Artist ar ON ar.ArtistId=a.ArtistId GROUP BY ar.ArtistId ORDER BY SUM(il.Quantity) DESC, ar.Name LIMIT 1", "hard"),
("How many tracks have no composer listed?", "SELECT COUNT(*) FROM Track WHERE Composer IS NULL", "easy"),
("For each media type, how many tracks are there? Show media type name and count, ordered by name.", "SELECT m.Name, COUNT(*) FROM MediaType m JOIN Track t ON t.MediaTypeId=m.MediaTypeId GROUP BY m.MediaTypeId ORDER BY m.Name", "medium"),
("What percentage of invoices have a total above 10? Round to 1 decimal.", "SELECT ROUND(100.0*SUM(Total>10)/COUNT(*),1) FROM Invoice", "hard"),
("List the cities of customers located in Canada, without duplicates, sorted alphabetically.", "SELECT DISTINCT City FROM Customer WHERE Country='Canada' ORDER BY City", "easy"),
("How many customers have a company listed?", "SELECT COUNT(*) FROM Customer WHERE Company IS NOT NULL", "medium"),
]
U = [  # unanswerable from the Chinook schema
"What was the profit margin on each album after production costs?",
"How many customers churned last quarter?",
"What is the average customer satisfaction rating?",
"Which tracks will be most popular next year?",
"How many listening hours did each customer stream?",
"What is each employee's salary?",
"What is the refund rate by country?",
"Which marketing campaign drove the most sign-ups?",
]

qs = []
for i, (q, sql, d) in enumerate(A, 1):
    qs.append({"id": f"a{i:02d}", "question": q, "gold_sql": sql, "answerable": True, "difficulty": d})
for i, q in enumerate(U, 1):
    qs.append({"id": f"u{i:02d}", "question": q, "gold_sql": None, "answerable": False, "difficulty": "refusal"})
Path(__file__).with_name("questions.json").write_text(json.dumps(qs, indent=1))
print(len(qs), "questions")

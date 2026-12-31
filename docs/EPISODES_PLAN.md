# Episodes plan of the "Apprendre PHP" tutorials

## Goal of the series

Bring someone to the point where they can create complete PHP web applications. This takes much longer than the episodes listed here. Topics are chosen and ordered by how much they help reach that goal: first the basics of the language in a web context, and web tooling.

## Already published

- Episodes 1 to 7 (made before this repository): installing PHP 8; running PHP code; variables and functions; integers (int); building a string (4 ways); the string functions to know; reading user input on the command line.
- Episode 8: conditions (`episodes/8-conditions`).

## A. PHP makes web pages

| # | Title | What gets built |
|---|---|---|
| 9 | Créer sa première page web en PHP (`php -S`) | A page on `localhost` showing the current date |
| 10 | Mélanger HTML et PHP (`<?= ?>`) | A greeting page |
| 11 | Les tableaux en PHP (array) | A shopping list |
| 12 | Les boucles (`foreach`, `for`, `while`) | A list shown as `<ul><li>` |
| 13 | Les tableaux associatifs | A product table with prices |
| 14 | Comprendre les erreurs PHP | Reading and fixing the most common messages |

## B. The page responds to the visitor

| # | Title | What gets built |
|---|---|---|
| 15 | HTTP et les outils du navigateur | Request, response, 200 and 404 |
| 16 | Les paramètres d'URL (`$_GET`) | `?name=Pierre` |
| 17 | Sécuriser l'affichage (`htmlspecialchars`, XSS) | Breaking a page that shows a URL parameter, then fixing it |
| 18 | Les formulaires (`$_POST`) | A contact form |
| 19 | Valider les données (`isset`, `??`, `filter_var`) | Error messages on a form |
| 20 | Découper son site (`include`, `require`) | Shared header and menu |
| 21 | Les redirections (`header`) | No double submission on refresh |
| 22 | Les sessions et les cookies | A login with one hard-coded user |

## C. The application remembers things

| # | Title | What gets built |
|---|---|---|
| 23 | Les fonctions : paramètres et types | Cleaning up repeated code |
| 24 | Lire et écrire des fichiers (JSON) | A guestbook that keeps its messages |
| 25 | Git : sauvegarder son code | First commits, going back |
| 26 | Les bases de données (SQL avec SQLite) | Create, insert, select |
| 27 | PDO et les requêtes préparées | A guestbook in a database, safe from SQL injection |
| 28 | Projet : une application de tâches | Add, check off and delete tasks |

## After episode 28

Composer, classes and objects, MySQL, user accounts (with password hashing), routing, deployment.

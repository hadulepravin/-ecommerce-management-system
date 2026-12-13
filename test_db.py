import os

import mysql.connector
from dotenv import load_dotenv

load_dotenv()

connection = mysql.connector.connect(
    host=os.environ["MYSQL_HOST"],
    port=int(os.environ.get("MYSQL_PORT", "3306")),
    user=os.environ["MYSQL_USER"],
    password=os.environ["MYSQL_PASSWORD"],
    database=os.environ["MYSQL_DATABASE"],
    connection_timeout=5,
)

cursor = None
try:
    cursor = connection.cursor()
    cursor.execute("SELECT 1")
    cursor.fetchone()
    print("Connection successful!")
finally:
    try:
        if cursor is not None:
            cursor.close()
    finally:
        connection.close()
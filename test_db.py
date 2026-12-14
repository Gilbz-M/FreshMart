
import psycopg

try:
    connection = psycopg.connect(
        host="localhost",
        port=5433,
        dbname="freshmart",
        user="freshmart_user",
        password="freshmart123"
    )

    print("SUCCESS: Connected to FreshMart PostgreSQL database!")

    connection.close()
    print("Database connection closed successfully.")

except Exception as error:
    print("DATABASE CONNECTION FAILED:")
    print(error)

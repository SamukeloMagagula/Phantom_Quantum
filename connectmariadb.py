import mariadb
import sys
try:
    conn = mariadb.connect(
        user="",
        password="",
        host="",
        database=""
    )
    print("Connected to MariaDB successfully!")
    conn.close()
except:
    print(f"Error connecting to MariaDB")
    sys.exit(1)

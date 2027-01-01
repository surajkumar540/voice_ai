import os

# Point tests at a dummy database so they never touch a real one.
# Port 1 has nothing listening, so a real connection attempt fails.
os.environ["DATABASE_URL"] = "postgresql+psycopg://test:test@127.0.0.1:1/test"

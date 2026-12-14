
# Use an official Python image
FROM python:3.12-slim

# Set the working directory
WORKDIR /app

# Copy dependency list
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy FreshMart application files
COPY . .

# Expose Flask application port
EXPOSE 5000

# Start FreshMart
CMD ["python", "app.py"]

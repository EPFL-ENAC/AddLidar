FROM python:3.10-alpine

# Set the working directory
WORKDIR /app

# Copy the necessary files into the container
COPY scanner.py .
COPY lib/ ./lib/
COPY job-batch-compression.template.yaml .
COPY job-batch-potree-converter.template.yaml .

# Install required dependencies
RUN apk add --no-cache \
    py3-pip \
    bash \
    && pip install --no-cache-dir \
    kubernetes \
    requests \
    pydantic \
    jinja2 \
    pyyaml \
    sqlite-utils

# Command to run the script with the specified arguments
CMD ["python", "scanner.py", "--original-root", "/lidar", "--zip-root", "/zips"]
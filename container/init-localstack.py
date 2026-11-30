import os

import boto3

s3_client = boto3.client(
    "s3",
    endpoint_url=f"http://localhost:4566",
    aws_access_key_id="test",
    aws_secret_access_key="test"
)

ENVIRONMENT = os.environ.get("ENVIRONMENT").lower()
BUCKET_PREFIX = os.environ.get("PLATFORM_AWS_S3_BUCKET_PREFIX", "heliumedu")

s3_client.create_bucket(Bucket=f"{BUCKET_PREFIX}.{ENVIRONMENT}.platform.static")
s3_client.create_bucket(Bucket=f"{BUCKET_PREFIX}.{ENVIRONMENT}.media")

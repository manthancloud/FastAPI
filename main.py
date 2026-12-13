import os
import uuid
from decimal import Decimal
import boto3
from botocore.exceptions import ClientError
from fastapi import FastAPI, HTTPException
from mangum import Mangum
from pydantic import BaseModel

app = FastAPI(title="FastAPI Serverless CRUD with DynamoDB")

# ---------------------------------------------------------
# DynamoDB Setup (Works both Locally and on AWS Lambda)
# ---------------------------------------------------------
# Leave DYNAMODB_ENDPOINT empty on AWS; set to http://localhost:8001 if using Docker locally
endpoint_url = os.environ.get("DYNAMODB_ENDPOINT")
region_name = os.environ.get("AWS_REGION", "ap-south-1")
table_name = os.environ.get("TABLE_NAME", "fastapi-crud-items")

dynamodb = boto3.resource(
    "dynamodb",
    region_name=region_name,
    endpoint_url=endpoint_url,
)
table = dynamodb.Table(table_name)


# ---------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------
class ItemCreate(BaseModel):
    name: str
    description: str | None = None
    price: float


class ItemUpdate(BaseModel):
    name: str
    description: str | None = None
    price: float


# ---------------------------------------------------------
# CRUD Endpoints
# ---------------------------------------------------------
@app.get("/")
def health_check():
    return {"status": "healthy", "table": table_name}


# CREATE
@app.post("/items", status_code=201)
def create_item(item: ItemCreate):
    item_id = str(uuid.uuid4())
    db_item = {
        "item_id": item_id,
        "name": item.name,
        "description": item.description or "",
        "price": Decimal(str(item.price)),  # DynamoDB requires Decimal instead of float
    }
    table.put_item(Item=db_item)
    return {
        "message": "Item created successfully",
        "item": {
            "item_id": item_id,
            "name": item.name,
            "description": item.description,
            "price": item.price,
        },
    }


# READ ALL
@app.get("/items")
def get_all_items():
    response = table.scan()
    return {"count": len(response.get("Items", [])), "items": response.get("Items", [])}


# READ ONE
@app.get("/items/{item_id}")
def get_item(item_id: str):
    response = table.get_item(Key={"item_id": item_id})
    item = response.get("Item")
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


# UPDATE
@app.put("/items/{item_id}")
def update_item(item_id: str, item: ItemUpdate):
    try:
        response = table.update_item(
            Key={"item_id": item_id},
            UpdateExpression="SET #n = :name, description = :desc, price = :price",
            ExpressionAttributeNames={"#n": "name"},  # 'name' is a reserved word in DynamoDB
            ExpressionAttributeValues={
                ":name": item.name,
                ":desc": item.description or "",
                ":price": Decimal(str(item.price)),
            },
            ConditionExpression="attribute_exists(item_id)",
            ReturnValues="ALL_NEW",
        )
        return {"message": "Item updated successfully", "item": response.get("Attributes")}
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise HTTPException(status_code=404, detail="Item not found")
        raise HTTPException(status_code=500, detail=str(e))


# DELETE
@app.delete("/items/{item_id}")
def delete_item(item_id: str):
    try:
        table.delete_item(
            Key={"item_id": item_id},
            ConditionExpression="attribute_exists(item_id)",
        )
        return {"message": "Item deleted successfully", "item_id": item_id}
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise HTTPException(status_code=404, detail="Item not found")
        raise HTTPException(status_code=500, detail=str(e))


# ---------------------------------------------------------
# AWS Lambda Entrypoint
# ---------------------------------------------------------
handler = Mangum(app)
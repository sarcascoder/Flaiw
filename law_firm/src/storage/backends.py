"""
Storage abstraction layer for different storage backends (S3, MinIO, local).
"""
import os
import io
from abc import ABC, abstractmethod
from typing import Optional, List, BinaryIO
from pathlib import Path
import hashlib


class StorageBackend(ABC):
    """Abstract base class for storage backends."""
    
    @abstractmethod
    def upload_file(self, file_path: str, object_key: str) -> str:
        """Upload a file to storage."""
        pass
    
    @abstractmethod
    def download_file(self, object_key: str, file_path: str) -> bool:
        """Download a file from storage."""
        pass
    
    @abstractmethod
    def list_objects(self, prefix: str = "") -> List[str]:
        """List objects with given prefix."""
        pass
    
    @abstractmethod
    def delete_object(self, object_key: str) -> bool:
        """Delete an object from storage."""
        pass
    
    @abstractmethod
    def get_object_url(self, object_key: str) -> str:
        """Get URL for an object."""
        pass


class LocalStorage(StorageBackend):
    """Local filesystem storage backend."""
    
    def __init__(self, base_path: str):
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
    
    def upload_file(self, file_path: str, object_key: str) -> str:
        """Upload file to local storage."""
        source = Path(file_path)
        destination = self.base_path / object_key
        destination.parent.mkdir(parents=True, exist_ok=True)
        
        import shutil
        shutil.copy2(source, destination)
        return str(destination)
    
    def download_file(self, object_key: str, file_path: str) -> bool:
        """Download file from local storage."""
        source = self.base_path / object_key
        if not source.exists():
            return False
        
        destination = Path(file_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        
        import shutil
        shutil.copy2(source, destination)
        return True
    
    def list_objects(self, prefix: str = "") -> List[str]:
        """List objects with given prefix."""
        prefix_path = self.base_path / prefix if prefix else self.base_path
        
        if not prefix_path.exists():
            return []
        
        objects = []
        for item in prefix_path.rglob("*"):
            if item.is_file():
                relative_path = item.relative_to(self.base_path)
                objects.append(str(relative_path))
        
        return objects
    
    def delete_object(self, object_key: str) -> bool:
        """Delete object from local storage."""
        file_path = self.base_path / object_key
        if file_path.exists():
            file_path.unlink()
            return True
        return False
    
    def get_object_url(self, object_key: str) -> str:
        """Get file:// URL for local object."""
        file_path = self.base_path / object_key
        return f"file://{file_path.absolute()}"


class S3Storage(StorageBackend):
    """AWS S3 storage backend."""
    
    def __init__(self, bucket: str, region: str = "us-east-1", 
                 access_key: Optional[str] = None, 
                 secret_key: Optional[str] = None,
                 endpoint: Optional[str] = None):
        try:
            import boto3
        except ImportError:
            raise ImportError("boto3 is required for S3 storage. Install with: pip install boto3")
        
        self.bucket = bucket
        self.region = region
        
        session_kwargs = {}
        if access_key and secret_key:
            session_kwargs.update({
                'aws_access_key_id': access_key,
                'aws_secret_access_key': secret_key
            })
        
        self.session = boto3.Session(**session_kwargs)
        
        client_kwargs = {'region_name': region}
        if endpoint:
            client_kwargs['endpoint_url'] = endpoint
        
        self.s3_client = self.session.client('s3', **client_kwargs)
    
    def upload_file(self, file_path: str, object_key: str) -> str:
        """Upload file to S3."""
        try:
            self.s3_client.upload_file(file_path, self.bucket, object_key)
            return f"s3://{self.bucket}/{object_key}"
        except Exception as e:
            raise Exception(f"Failed to upload {file_path} to S3: {e}")
    
    def download_file(self, object_key: str, file_path: str) -> bool:
        """Download file from S3."""
        try:
            Path(file_path).parent.mkdir(parents=True, exist_ok=True)
            self.s3_client.download_file(self.bucket, object_key, file_path)
            return True
        except Exception:
            return False
    
    def list_objects(self, prefix: str = "") -> List[str]:
        """List objects in S3 bucket with prefix."""
        try:
            response = self.s3_client.list_objects_v2(
                Bucket=self.bucket,
                Prefix=prefix
            )
            return [obj['Key'] for obj in response.get('Contents', [])]
        except Exception:
            return []
    
    def delete_object(self, object_key: str) -> bool:
        """Delete object from S3."""
        try:
            self.s3_client.delete_object(Bucket=self.bucket, Key=object_key)
            return True
        except Exception:
            return False
    
    def get_object_url(self, object_key: str) -> str:
        """Get S3 URL for object."""
        return f"s3://{self.bucket}/{object_key}"


def create_storage_backend(config: dict) -> StorageBackend:
    """Factory function to create storage backend based on configuration."""
    storage_type = config.get('type', 'local')
    
    if storage_type == 'local':
        base_path = config.get('base_path', 'data/storage')
        return LocalStorage(base_path)
    
    elif storage_type == 's3':
        return S3Storage(
            bucket=config['bucket'],
            region=config.get('region', 'us-east-1'),
            access_key=config.get('access_key'),
            secret_key=config.get('secret_key'),
            endpoint=config.get('endpoint')
        )
    
    else:
        raise ValueError(f"Unsupported storage type: {storage_type}")


def calculate_file_hash(file_path: str, algorithm: str = 'sha256') -> str:
    """Calculate hash of a file."""
    hash_func = hashlib.new(algorithm)
    
    with open(file_path, 'rb') as f:
        for chunk in iter(lambda: f.read(4096), b""):
            hash_func.update(chunk)
    
    return hash_func.hexdigest()
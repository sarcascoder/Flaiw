"""
Core configuration management for the legal document verification system.
"""
import os
import yaml
from typing import Dict, Any, Optional
from pathlib import Path


class Config:
    """Configuration manager for the application."""
    
    def __init__(self, config_path: Optional[str] = None):
        if config_path is None:
            config_path = os.getenv("CONFIG_PATH", "config/config.yaml")
        
        self.config_path = Path(config_path)
        self._config = self._load_config()
    
    def _load_config(self) -> Dict[str, Any]:
        """Load configuration from YAML file with environment variable substitution."""
        if not self.config_path.exists():
            raise FileNotFoundError(f"Configuration file not found: {self.config_path}")
        
        with open(self.config_path, 'r') as file:
            content = file.read()
            
        # Replace environment variables
        content = self._substitute_env_vars(content)
        
        return yaml.safe_load(content)
    
    def _substitute_env_vars(self, content: str) -> str:
        """Substitute ${VAR_NAME} with environment variables."""
        import re
        
        def replace_env_var(match):
            var_name = match.group(1)
            return os.getenv(var_name, match.group(0))
        
        return re.sub(r'\$\{([^}]+)\}', replace_env_var, content)
    
    def get(self, key: str, default: Any = None) -> Any:
        """Get configuration value using dot notation."""
        keys = key.split('.')
        value = self._config
        
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        
        return value
    
    @property
    def storage(self) -> Dict[str, Any]:
        return self.get('storage', {})
    
    @property
    def database(self) -> Dict[str, Any]:
        return self.get('database', {})
    
    @property
    def ocr(self) -> Dict[str, Any]:
        return self.get('ocr', {})
    
    @property
    def models(self) -> Dict[str, Any]:
        return self.get('models', {})
    
    @property
    def document_types(self) -> list:
        return self.get('document_types', [])
    
    @property
    def registries(self) -> Dict[str, Any]:
        return self.get('registries', {})
    
    @property
    def processing(self) -> Dict[str, Any]:
        return self.get('processing', {})


# Global configuration instance
config = Config()
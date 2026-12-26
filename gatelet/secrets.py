"""Load credentials from AWS or Azure into the environment.

SECRETS_SOURCE chooses where they come from:
    env     only .env and system variables (default)
    aws     also AWS Secrets Manager, named by AWS_SECRET_NAME
    azure   also Azure Key Vault, at AZURE_VAULT_URL

No cloud keys go in the code: each SDK uses its normal login.
"""
import importlib
import json
import os


def driver(module, package):
    try:
        return importlib.import_module(module)
    except ImportError:
        raise ImportError(f"Run: pip install {package}") from None


def from_aws(secret_name):
    """One AWS secret holding JSON: {"DATABASE_URL": "...", "API_KEY": "..."}"""
    boto3 = driver("boto3", "boto3")
    client = boto3.client("secretsmanager", region_name=os.getenv("AWS_REGION") or None)
    text = client.get_secret_value(SecretId=secret_name).get("SecretString")
    try:
        values = json.loads(text)
        return {name: str(value) for name, value in values.items()}
    except (TypeError, ValueError, AttributeError):
        # "from None" keeps the secret text out of the error message
        raise ValueError(f"AWS secret {secret_name} must be a JSON object") from None


def from_azure(vault_url):
    """Secrets in a Key Vault. DATABASE-URL there becomes DATABASE_URL here."""
    identity = driver("azure.identity", "azure-identity")
    keyvault = driver("azure.keyvault.secrets", "azure-keyvault-secrets")
    client = keyvault.SecretClient(vault_url, identity.DefaultAzureCredential())

    wanted = os.getenv("AZURE_SECRET_NAMES", "")
    names = [name.strip() for name in wanted.split(",") if name.strip()]
    if not names:  # none listed: read every enabled secret
        names = [item.name for item in client.list_properties_of_secrets() if item.enabled]

    return {name.replace("-", "_").upper(): client.get_secret(name).value for name in names}


SOURCES = {"aws": from_aws, "azure": from_azure}


# source name -> the setting that says which secret to read
SETTINGS = {"aws": "AWS_SECRET_NAME", "azure": "AZURE_VAULT_URL"}


def chosen_sources():
    """Return (source, target) pairs from the settings."""
    choice = os.getenv("SECRETS_SOURCE", "").strip().lower()

    if not choice:  # older style: SECRETS=aws:name,azure:url
        old = [item.strip() for item in os.getenv("SECRETS", "").split(",")]
        pairs = [tuple(item.partition(":")[::2]) for item in old if item]
    else:
        names = [name.strip() for name in choice.split(",")]
        pairs = [(name, os.getenv(SETTINGS.get(name, ""), "")) for name in names if name != "env"]

    for kind, target in pairs:
        if kind not in SOURCES:
            raise ValueError("SECRETS_SOURCE must be env, aws or azure")
        if not target:
            raise ValueError(f"Set {SETTINGS[kind]} to use {kind} secrets")
    return pairs


def load_secrets(keep=()):
    """Add secrets to the environment. Names in `keep` are not replaced."""
    for kind, target in chosen_sources():
        for name, value in SOURCES[kind](target).items():
            if name not in keep and value is not None:
                os.environ[name] = value

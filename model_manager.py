"""
Voice Shield — Model Manager

Handles downloading, verifying, and swapping Vosk models.
SHA-256 hash verification on every model load.
"""

import hashlib
import json
import os
import urllib.request
import zipfile
from datetime import datetime, timezone

MODELS_DIR = os.path.join(os.path.dirname(__file__), "models")
REGISTRY_PATH = os.path.join(MODELS_DIR, "registry.json")


def load_registry():
    with open(REGISTRY_PATH, "r") as f:
        return json.load(f)


def save_registry(registry):
    with open(REGISTRY_PATH, "w") as f:
        json.dump(registry, f, indent=2)
        f.write("\n")


def get_active_model_id():
    registry = load_registry()
    for m in registry["models"]:
        if m.get("active"):
            return m["id"]
    return registry.get("default_model")


def get_model_path(model_id=None):
    if model_id is None:
        model_id = get_active_model_id()
    return os.path.join(MODELS_DIR, model_id)


def hash_directory(path):
    """SHA-256 hash of all files in a directory (sorted, deterministic)."""
    h = hashlib.sha256()
    for root, _, files in sorted(os.walk(path)):
        for fname in sorted(files):
            fpath = os.path.join(root, fname)
            rel = os.path.relpath(fpath, path)
            h.update(rel.encode())
            with open(fpath, "rb") as f:
                while True:
                    chunk = f.read(8192)
                    if not chunk:
                        break
                    h.update(chunk)
    return h.hexdigest()


def install_model(model_id):
    """Download and extract a model from the registry."""
    registry = load_registry()
    model = next((m for m in registry["models"] if m["id"] == model_id), None)
    if not model:
        print(f"Model '{model_id}' not found in registry.")
        return False

    model_path = os.path.join(MODELS_DIR, model_id)
    if os.path.isdir(model_path):
        print(f"Model '{model_id}' already installed at {model_path}")
        return True

    os.makedirs(MODELS_DIR, exist_ok=True)
    zip_path = os.path.join(MODELS_DIR, f"{model_id}.zip")

    print(f"Downloading {model['name']} ({model['size_bytes'] // 1_000_000}MB)...")
    urllib.request.urlretrieve(model["url"], zip_path)

    print("Extracting...")
    with zipfile.ZipFile(zip_path, "r") as z:
        z.extractall(MODELS_DIR)
    os.remove(zip_path)

    # Compute and store hash
    sha256 = hash_directory(model_path)
    model["installed"] = True
    model["installed_at"] = datetime.now(timezone.utc).isoformat()
    model["sha256"] = sha256
    save_registry(registry)

    print(f"Installed '{model_id}' (SHA-256: {sha256[:16]}...)")
    return True


def verify_model(model_id=None):
    """Verify a model's integrity against its stored hash."""
    if model_id is None:
        model_id = get_active_model_id()

    registry = load_registry()
    model = next((m for m in registry["models"] if m["id"] == model_id), None)
    if not model:
        return False, "Model not in registry"

    model_path = os.path.join(MODELS_DIR, model_id)
    if not os.path.isdir(model_path):
        return False, "Model not installed"

    stored_hash = model.get("sha256")
    if not stored_hash:
        # First verification -- compute and store
        sha256 = hash_directory(model_path)
        model["sha256"] = sha256
        model["verified_at"] = datetime.now(timezone.utc).isoformat()
        save_registry(registry)
        return True, f"Hash recorded: {sha256[:16]}..."

    current_hash = hash_directory(model_path)
    if current_hash == stored_hash:
        model["verified_at"] = datetime.now(timezone.utc).isoformat()
        save_registry(registry)
        return True, "Integrity verified"
    else:
        return False, f"HASH MISMATCH — expected {stored_hash[:16]}..., got {current_hash[:16]}..."


def set_active_model(model_id):
    """Switch the active model."""
    registry = load_registry()
    found = False
    for m in registry["models"]:
        if m["id"] == model_id:
            if not m.get("installed"):
                print(f"Model '{model_id}' is not installed. Run install first.")
                return False
            m["active"] = True
            found = True
        else:
            m["active"] = False

    if not found:
        print(f"Model '{model_id}' not found in registry.")
        return False

    save_registry(registry)
    print(f"Active model set to '{model_id}'")
    return True


def list_models():
    """Print all models with their status."""
    registry = load_registry()
    print(f"\n{'ID':<40} {'Name':<20} {'Size':<8} {'Installed':<10} {'Active':<7} {'Verified'}")
    print("-" * 110)
    for m in registry["models"]:
        verified = m.get("verified_at", "never")[:10] if m.get("verified_at") else "never"
        print(
            f"{m['id']:<40} {m['name']:<20} {m['size']:<8} "
            f"{'yes' if m.get('installed') else 'no':<10} "
            f"{'*' if m.get('active') else '':<7} {verified}"
        )
    print()


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        list_models()
        sys.exit(0)

    cmd = sys.argv[1]

    if cmd == "list":
        list_models()
    elif cmd == "install":
        if len(sys.argv) < 3:
            print("Usage: python3 model_manager.py install <model-id>")
            sys.exit(1)
        install_model(sys.argv[2])
    elif cmd == "verify":
        model_id = sys.argv[2] if len(sys.argv) > 2 else None
        ok, msg = verify_model(model_id)
        print(f"{'PASS' if ok else 'FAIL'}: {msg}")
    elif cmd == "activate":
        if len(sys.argv) < 3:
            print("Usage: python3 model_manager.py activate <model-id>")
            sys.exit(1)
        set_active_model(sys.argv[2])
    else:
        print(f"Unknown command: {cmd}")
        print("Commands: list, install <id>, verify [id], activate <id>")

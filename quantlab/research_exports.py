"""Portable source and input manifests for retained user-authored research."""
import hashlib

from .research_scripts import load_receipt
from .store import canonical, digest

LANGUAGES = {
    "python": ("py", "text/x-python"),
    "cpp": ("cpp", "text/x-c++src"),
    "sql": ("sql", "application/sql"),
}


def export_source(store, identifier):
    receipt = load_receipt(store, identifier)
    if receipt.get("kind") != "research_script":
        raise ValueError("Select saved Python, SQL or C++ research code")
    source = store.read_blob(receipt["source_blob_hash"])
    extension, media_type = LANGUAGES[receipt["language"]]
    content = source["script"]
    sha = hashlib.sha256(content.encode("utf-8")).hexdigest()
    if sha != receipt["script_sha256"]:
        raise RuntimeError("Research source export integrity failure")
    filename = "research-" + receipt["id"][:12] + "." + extension
    manifest = {
        "schema": "quantlab2.research-source-export.v1",
        "script_id": receipt["id"],
        "script_receipt_hash": receipt["receipt_hash"],
        "created_at": receipt["created_at"],
        "name": receipt["name"],
        "language": receipt["language"],
        "status": receipt["status"],
        "filename": filename,
        "content_sha256": sha,
        "source_blob_hash": receipt["source_blob_hash"],
        "inputs": source.get("inputs"),
        "input_sha256": receipt["input_sha256"],
        "datasets": receipt.get("datasets", []),
        "asset_selections": source.get("asset_selections", []),
        "runtime": {key: receipt[key] for key in ("image_id", "recipe", "runtime_sha256", "runtime_receipt_hash") if key in receipt},
        "outputs": [{key: item[key] for key in ("name", "media_type", "bytes", "sha256", "kind") if key in item}
                    for item in receipt.get("artifacts", [])],
        "data_policy": "Dataset references and output identities are included; dataset bytes and provider credentials are not added.",
    }
    manifest["manifest_sha256"] = digest(manifest)
    return {"filename": filename, "media_type": media_type, "content": content, "sha256": sha,
            "manifest_filename": "research-" + receipt["id"][:12] + ".manifest.json",
            "manifest": manifest, "manifest_json": canonical(manifest).decode("utf-8")}

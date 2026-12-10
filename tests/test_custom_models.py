"""Bring-your-own model: checks, install, listing and safety (offline, with a tiny ONNX model)."""

import json
import time
import zipfile

import numpy as np
import pytest

onnx = pytest.importorskip("onnx")
from onnx import TensorProto, helper  # noqa: E402

from earnings_sentiment import config, custom_models, models  # noqa: E402


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(models, "fetch_manifest", lambda force=False: [])
    models.load_model.cache_clear()


def tiny_model(folder, id2label=None, extra_input=None):
    """input_ids -> float -> mean -> x [1, 3] weights: a real ONNX graph that outputs three logits."""
    folder.mkdir(parents=True, exist_ok=True)
    inputs = [helper.make_tensor_value_info("input_ids", TensorProto.INT64, ["b", "s"]),
              helper.make_tensor_value_info("attention_mask", TensorProto.INT64, ["b", "s"])]
    if extra_input:
        inputs.append(helper.make_tensor_value_info(extra_input, TensorProto.INT64, ["b", "s"]))
    w = helper.make_tensor("w", TensorProto.FLOAT, [1, 3], [0.01, -0.01, 0.0])
    nodes = [helper.make_node("Cast", ["input_ids"], ["f"], to=TensorProto.FLOAT),
             helper.make_node("ReduceMean", ["f"], ["m"], keepdims=1, axes=[1]),
             helper.make_node("MatMul", ["m", "w"], ["logits"])]
    graph = helper.make_graph(nodes, "tiny", inputs, [helper.make_tensor_value_info("logits", TensorProto.FLOAT, ["b", 3])], [w])
    m = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    m.ir_version = 8
    onnx.save(m, str(folder / "model.onnx"))
    from tokenizers import Tokenizer, pre_tokenizers
    from tokenizers import models as tm

    vocab = {"[PAD]": 0, "[UNK]": 1, **{w: i + 2 for i, w in enumerate("revenue increased decreased the and of".split())}}
    tok = Tokenizer(tm.WordLevel(vocab, unk_token="[UNK]"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    tok.save(str(folder / "tokenizer.json"))
    (folder / "config.json").write_text(json.dumps({"id2label": id2label or {"0": "positive", "1": "negative", "2": "neutral"},
                                                    "max_position_embeddings": 128}))
    return folder


def wait(job):
    for _ in range(200):
        st = custom_models.status(job["id"])
        if st["status"] != "running":
            return st
        time.sleep(0.05)
    raise AssertionError("timed out")


def test_add_from_folder_lists_and_runs(tmp_path):
    src = tiny_model(tmp_path / "my-model")
    st = wait(custom_models.start("folder", str(src), "My finance model"))
    assert st["status"] == "done", st["error"]
    mid = st["model_id"]
    assert mid == "custom-my-finance-model" and mid in models.installed_models()
    assert st["result"]["sentences_per_sec"] > 0 and st["result"]["agreement"] is None  # no reference model installed
    cfg = json.loads((models.model_dir(mid) / "config.json").read_text())
    assert cfg["labels"] == ["positive", "negative", "neutral"] and cfg["inputs"] == ["input_ids", "attention_mask"]
    entry = next(m for m in models.catalog() if m["id"] == mid)
    assert entry["custom"] and entry["name"] == "My finance model" and models.display_name(mid) == "My finance model"
    probs = models.load_model(mid).predict(["revenue increased"])
    assert np.isclose(probs[0].positive + probs[0].negative + probs[0].neutral, 1.0)


def test_agreement_with_reference_model(tmp_path):
    a = wait(custom_models.start("folder", str(tiny_model(tmp_path / "a")), "Ref"))
    models.set_active(a["model_id"])
    b = wait(custom_models.start("folder", str(tiny_model(tmp_path / "b")), "Twin"))
    assert b["result"]["agreement"] == 1.0 and b["result"]["reference"] == "Ref"


def test_rejects_non_sentiment_labels_and_bad_inputs(tmp_path):
    st = wait(custom_models.start("folder", str(tiny_model(tmp_path / "x", {"0": "LABEL_0", "1": "LABEL_1", "2": "LABEL_2"})), "X"))
    assert st["status"] == "error" and "aren't positive, negative and neutral" in st["error"]
    st = wait(custom_models.start("folder", str(tiny_model(tmp_path / "y", extra_input="pixel_values")), "Y"))
    assert st["status"] == "error" and "inputs" in st["error"]
    assert models.installed_models() == []


def test_zip_link_ignores_paths_inside_archive(tmp_path, monkeypatch):
    src = tiny_model(tmp_path / "z")
    zpath = tmp_path / "m.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        for n in ("model.onnx", "tokenizer.json", "config.json"):
            z.write(src / n, f"../../evil/{n}")
    monkeypatch.setattr(custom_models, "_download", lambda url, dest, job, label: dest.write_bytes(zpath.read_bytes()))
    st = wait(custom_models.start("url", "https://example.com/m.zip", "Zipped"))
    assert st["status"] == "done", st["error"]
    assert not (tmp_path / "evil").exists()


def test_hf_without_onnx_explains_conversion(monkeypatch):
    class R:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"siblings": [{"rfilename": f} for f in ("config.json", "pytorch_model.bin", "tokenizer.json")]}
    monkeypatch.setattr(custom_models.requests, "get", lambda *a, **k: R())
    st = wait(custom_models.start("hf", "someone/finance-bert"))
    assert st["status"] == "error" and "no ONNX version" in st["error"] and "optimum-cli" in st["error"]


def test_model_ids_cannot_escape_the_models_folder():
    with pytest.raises(models.ModelError):
        models.remove("..")
    with pytest.raises(models.ModelError):
        models.model_dir("../settings")
    assert models.is_installed("..") is False and models.disk_usage("..") == 0

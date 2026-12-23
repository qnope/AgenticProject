import os

import pytest
from art import DICE, DIRECTION, PAWN, asset_story, deliver, make, with_assets
from chain import replace
from media import png, wav

from agentic_project import (
    AssetRejectedError,
    DocumentFormatError,
    UnknownIdentifierError,
    WorkflowError,
    acceptance,
)

PAWNS = {"rouge": png(), "bleu": png(extra=b"")}


def tree(p):
    base = p.path / "assets"
    return {f.relative_to(base).as_posix() for f in base.rglob("*") if f.is_file()}


# -- delivery ----------------------------------------------------------------
def test_delivery_waits_for_the_end_of_the_story():
    p = with_assets()
    story = asset_story(p, ["ART-01", "ART-02"])
    asset = deliver(p, "ART-01", PAWNS, tool="gen", model="v1", seed=42, prompt="Un pion.\n")
    assert asset.files == {} and asset.record is None
    folder = p.path / "assets" / "en_attente" / "ART-01"
    assert asset.pending_files == {"rouge": folder / "rouge.png", "bleu": folder / "bleu.png"}
    with pytest.raises(WorkflowError, match="ART-02 has no pending delivery"):
        story.mark_as_done()
    assert asset.files == {}
    deliver(p, "ART-02", wav(), origin="licensed", license="Achat n° 12")
    story.mark_as_done()
    assert story.is_done and asset.pending_files == {}
    assert tree(p) == {"ART-01/fiche.md", "ART-01/rouge.png", "ART-01/bleu.png", "ART-02/fiche.md", "ART-02/default.wav"}
    assert asset.files["rouge"].read_bytes() == PAWNS["rouge"]
    record = asset.record
    assert (record.id, record.story, record.origin, record.license) == ("ART-01", "ART-S01", "generated", "CC0")
    assert (record.tool, record.model, record.seed, record.prompt) == ("gen", "v1", 42, "Un pion.\n")
    assert record.spec == asset.fingerprint and record.properties == asset.spec
    assert p.asset("ART-02").record.tool is None


def test_every_reason_is_given_at_once():
    p = with_assets()
    asset_story(p)
    with pytest.raises(AssetRejectedError) as e:
        deliver(p, "ART-01", {"rouge": png(32, 16, alpha=False), "vert": png()})
    assert e.value.reasons == [
        "unknown variant 'vert'",
        "rouge: size is 32x16, expected 64x16",
        "rouge: the image has no transparency",
        "bleu: this variant is missing",
    ]
    with pytest.raises(AssetRejectedError, match="rouge, bleu"):
        deliver(p, "ART-01", png())
    assert not (p.path / "assets").exists()


def test_unreadable_files(tmp_path):
    p = with_assets()
    asset_story(p, ["ART-02"])
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)  # opening it would block for ever
    for path in (tmp_path / "nothing.wav", tmp_path, pipe):
        with pytest.raises(AssetRejectedError, match="no such file"):
            p.deliver_asset("ART-02", path, origin="made", license="CC0")


def test_files_that_are_too_big(monkeypatch):
    p = with_assets()
    asset_story(p, ["ART-02"])
    monkeypatch.setattr("agentic_project.verification.MAX_BYTES", 1000)
    with pytest.raises(AssetRejectedError, match="limit"):
        deliver(p, "ART-02", wav())


def test_delivery_needs_a_story_in_progress():
    p = with_assets()
    with pytest.raises(WorkflowError, match="no asset story"):
        deliver(p, "ART-01", PAWNS)
    story = asset_story(p, ["ART-02"])
    with pytest.raises(WorkflowError, match="no asset story"):
        deliver(p, "ART-01", PAWNS)
    with pytest.raises(UnknownIdentifierError):
        deliver(p, "ART-09", PAWNS)
    other = asset_story(p, ["ART-02"])
    with pytest.raises(WorkflowError, match=f"{story.id}, {other.id}"):
        deliver(p, "ART-02", wav())


def test_origin_and_license_are_required():
    p = with_assets()
    asset_story(p, ["ART-02"])
    for wrong in ({"origin": "stolen"}, {"license": " "}, {"tool": ""}, {"prompt": "---\n"}):
        with pytest.raises(ValueError):
            deliver(p, "ART-02", wav(), **wrong)
    assert p.asset("ART-02").pending_files == {}


def test_delivering_again_replaces_the_pending_files():
    p = with_assets()
    asset_story(p, ["ART-02"])
    deliver(p, "ART-02", wav(0.3))
    with pytest.raises(AssetRejectedError):
        deliver(p, "ART-02", wav(3))
    pending = p.asset("ART-02").pending_files["default"]
    assert pending.read_bytes() == wav(0.3)
    deliver(p, "ART-02", wav(0.4))
    assert pending.read_bytes() == wav(0.4)
    p.deliver_asset("ART-02", pending, origin="made", license="CC0")  # its own source
    assert pending.read_bytes() == wav(0.4)


# -- acceptance --------------------------------------------------------------
def test_failure_keeps_the_pending_and_the_accepted_files():
    p = with_assets()
    make(p, "ART-02", wav(0.3))
    asset = p.asset("ART-02")
    story = asset_story(p, ["ART-02"])
    deliver(p, "ART-02", wav(0.4))
    story.fail("Trop grave.")
    assert asset.files["default"].read_bytes() == wav(0.3)
    assert asset.pending_files["default"].read_bytes() == wav(0.4)
    assert str(asset.pending_files["default"]) in story.context()
    story.reset()
    story.start()
    deliver(p, "ART-02", wav(0.5))
    story.mark_as_done()
    assert asset.files["default"].read_bytes() == wav(0.5) and asset.record.story == story.id


def test_direction_changed_since_the_delivery():
    p = with_assets()
    story = asset_story(p, ["ART-02"])
    deliver(p, "ART-02", wav())
    p.write_art_direction({**DIRECTION, "Interdits": ["Texte"]}).approve()
    with pytest.raises(WorkflowError, match="art direction has changed"):
        story.mark_as_done()
    deliver(p, "ART-02", wav())
    story.mark_as_done()


def test_specification_changed_since_the_start():
    p = with_assets()
    story = asset_story(p, ["ART-02"])
    deliver(p, "ART-02", wav())
    p.asset_docs[0].update({"ART-02": {"spec": {**DICE["spec"], "duration": "0.2-2"}}})
    p.asset_docs[0].approve()
    with pytest.raises(WorkflowError, match="changed since ART-S01 was started"):
        deliver(p, "ART-02", wav())
    story.fail("")
    story.reset()
    story.start()
    with pytest.raises(WorkflowError, match="ART-02 has changed since the delivery"):
        story.mark_as_done()


def test_pending_files_changed_by_hand():
    p = with_assets()
    story = asset_story(p, ["ART-02"])
    pending = deliver(p, "ART-02", wav()).pending_files["default"]
    pending.write_bytes(wav(0.6))
    with pytest.raises(WorkflowError, match="not the file that was delivered"):
        story.mark_as_done()
    pending.unlink()
    with pytest.raises(WorkflowError, match="not the file that was delivered"):
        story.mark_as_done()


def test_delivery_of_another_story_does_not_count():
    p = with_assets()
    first = asset_story(p, ["ART-02"])
    deliver(p, "ART-02", wav())
    first.fail("")
    second = asset_story(p, ["ART-02"])
    with pytest.raises(WorkflowError, match="belongs to ART-S01"):
        second.mark_as_done()


def test_files_of_former_variants_are_removed():
    p = with_assets()
    make(p, "ART-01", PAWNS)
    note = p.path / "assets" / "ART-01" / "note.txt"
    note.write_text("à garder")
    p.asset_docs[0].update({"ART-01": {"spec": {**PAWN["spec"], "variants": "rouge"}}})
    p.asset_docs[0].approve()
    make(p, "ART-01", {"rouge": png()})
    assert tree(p) == {"ART-01/fiche.md", "ART-01/rouge.png", "ART-01/note.txt"}


@pytest.mark.parametrize("step", ["write_record", "clear", "unlink"])
def test_interruption(monkeypatch, step):
    p = with_assets()
    make(p, "ART-02", wav(0.3))
    story = asset_story(p, ["ART-01", "ART-02"])
    deliver(p, "ART-01", PAWNS)
    deliver(p, "ART-02", wav(0.4))

    def stop(*args, **kw):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        if step == "unlink":
            patch.setattr("pathlib.Path.unlink", stop)
        else:
            patch.setattr(acceptance, step, stop)
        with pytest.raises(KeyboardInterrupt):
            story.mark_as_done()
    assert story.is_done == (step != "write_record")
    story.mark_as_done()
    assert story.is_done and p.asset("ART-02").files["default"].read_bytes() == wav(0.4)
    assert not [f for f in tree(p) if f.startswith("en_attente")]
    with pytest.raises(WorkflowError, match="it is done"):  # nothing left to finish
        story.mark_as_done()


# -- records -----------------------------------------------------------------
def test_confirm_direction():
    p = with_assets()
    asset = p.asset("ART-02")
    with pytest.raises(WorkflowError, match="no accepted file"):
        asset.confirm_direction()
    make(p, "ART-02", wav())
    before = asset.record
    p.write_art_direction({**DIRECTION, "Interdits": ["Texte"]})
    with pytest.raises(WorkflowError, match="direction.md"):
        asset.confirm_direction()
    p.art_direction.approve()
    asset.confirm_direction()
    assert asset.record.direction != before.direction and asset.record.hashes == before.hashes


@pytest.mark.parametrize(
    "old, new",
    [
        ("name: default.wav", "name: ../../prd.md"),
        ("name: default.wav", "name: other.wav"),
        ("license: CC0\n", ""),
        ("type: sound", "type: noise"),
        ("id: ART-02", "id: ART-01"),
        ("origin: generated", "origin: found"),
    ],
)
def test_malformed_record(old, new):
    p = with_assets()
    make(p, "ART-02", wav())
    replace(p.path / "assets" / "ART-02" / "fiche.md", old, new)
    for read in (lambda a: a.files, lambda a: a.record, lambda a: a.confirm_direction()):
        with pytest.raises(DocumentFormatError):
            read(p.asset("ART-02"))


def test_identifiers_of_existing_files_are_not_given_again():
    p = with_assets()
    make(p, "ART-02", wav())
    p.story("ART-S01").path.unlink()
    p.asset_docs[0].path.unlink()
    assert p.next_id("ART") == "ART-03"


def test_an_asset_of_a_project_equals_its_content():
    p = with_assets()
    (content, _) = p.asset_docs[0].content.assets
    assert p.asset("ART-01") == content and content == p.asset("ART-01")
    assert hash(p.asset("ART-01")) == hash(content) and p.asset("ART-02") != content

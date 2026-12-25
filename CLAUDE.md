# AgenticProject

AgenticProject is a Python library for managing agentic projects, persisted to disk. A project is a **document chain**: prompt → PRD → functional documents (one per domain) and technical documents → user stories → code. Projects that need images, sounds, models or fonts add an **artistic branch**: PRD → art direction → inventory of assets → asset stories → delivered files.

The library runs no agent and calls no model. It stores documents and files, checks the links between them and tells which stories are ready. It generates no final asset, only placeholders. Orchestration and judging what texts mean happen elsewhere.

## Storage layout

Projects live under `<HOME>/AgenticProjects`, or under the directory given by the `AGENTIC_PROJECTS_PATH` environment variable when it is set.

```
<root>/
  {ProjectName}/
    project.json     # project name (validated against a JSON schema)
    prd.md           # needs
    fonctionnel/     # business rules
      index.md       # generated
      {domain}.md
      {domain}/      # a big domain may be split into several files
        index.md     # ordinary document: common context of the domain
        {name}.md
    technique/
      index.md       # generated
      technique.md   # the only one at first, split when it grows too long:
      {name}.md      # stack, donnees, api, structure (with conventions and tests)
    backlog/
      {domain}/{ID}.md
      archive/{ID}.md  # done stories put away
    matrice.json     # generated
    artistique/      # only with an artistic branch, like assets/
      index.md       # generated
      direction.md   # style guide
      references/    # reference images and sounds
      inventaire/{family}.md  # one file per family of assets
    backlog/artistique/ART-S01.md  # asset stories
    assets/
      manifeste.json # generated
      provisoires/   # generated placeholders
      en_attente/{ID}/  # delivered, not accepted yet
      {ID}/          # accepted: fiche.md and one file per variant
```

File and folder names are constants in `layout.py`. Everything from `prd.md` down is created on demand.

## project.json

`project.json` marks a folder as a project and holds its `name`, a string. It must be validated against a JSON schema on every read and write.

Former versions of the library also kept a specification (`spec.md`) and tasks (`tasks/`) there. Such projects still open: these files and the keys `spec_state` and `tasks` are ignored and left alone.

## Document chain: principles

1. **Markdown is the only source of truth.** Texts, statuses and links live in the `.md` files. `matrice.json`, `manifeste.json`, the placeholders and the generated `index.md` are disposable: rebuilt by the code, never read back.
2. **Links are identifiers, never paths.** Moving or renaming a file breaks nothing.
3. **An identifier is never renumbered nor reused.** An abandoned element stays in its file as `obsolete`; `project.write()` refuses to drop one.
4. **A done story is never modified nor reopened.** A change leads to a new story.
5. **The control is deterministic code.** It checks links, not meaning.

## Document chain: formats

Each file starts with a YAML header, managed by the library and checked against a JSON schema (`headers.py`): unknown keys are errors. Approving a document or moving a story forward changes the header and keeps the body byte for byte. Keys and statuses are in English, contents in the project's language.

| File | Header written by hand | Added by the library |
|---|---|---|
| `prd.md`, `technique/*.md` | `status` | `approved_body` |
| `artistique/direction.md` | `status` | `approved_body`, `approved_references` |
| `artistique/inventaire/*.md` | `status` | `approved_body`, `approved_needs`, `approved_rules` |
| `fonctionnel/**/*.md` | `domain`, `prefix`, `status` | `approved_body`, `approved_needs` |
| `backlog/**/*.md` | `id`, `title`, `kind`, `status`, `covers`, `removes`, `depends_on`, `touches`, optional `uses` | `started_rules`, `last_failure` |

Identifiers have at least two digits, zero-padded to two: `PRD-03` (need), `PROP-04` (rule), `ART-12` (asset), `PROP-S12` (story). A domain has one prefix of its own, whatever its number of files. Reserved: the prefixes `PRD`, `TECH` and `ART`, the domains `index`, `archive`, `technique` and `artistique`.

Needs and rules are single list items:

```markdown
- **PRD-03** [active]: Un joueur peut acheter une case libre.
- **PROP-04** [active] (PRD-03, PRD-04): Le loyer double si le propriétaire a tout le groupe.
  Indented lines belong to the element above.
```

- A line that looks like a definition but is malformed is an error with its file and line, never skipped: wrong bullet or status, one-digit number, indented definition, code block left open...
- An identifier cited elsewhere in the text defines nothing. Code blocks are ignored.

Story header:

```yaml
id: PROP-S12
title: Payer le loyer d'un groupe complet
kind: feature            # or technical, or asset
status: todo
covers: [PROP-04]        # active rules implemented
removes: []              # obsolete rules whose code is removed
depends_on: [PROP-S03]
touches: [donnees.md]    # technical documents concerned
uses: [ART-12]           # assets shown or played, left out when there are none
```

A `feature` story cites at least one rule in `covers` or `removes`; a `technical` one may cite none. A technical story that belongs to no functional domain goes to the domain `technique` and is numbered `TECH-S01`.

## Document chain: life cycle

- Needs and rules: `active` or `obsolete`.
- Documents: `draft` or `approved`. Writing a document makes it a `draft`.
- Stories: `todo` → `in_progress` → `done`, or `in_progress` → `failed` → `todo`. `done` is final.

Order enforced by the API (`WorkflowError` otherwise). "Approved" means approved *and unchanged since*:

- writing or approving a functional or technical document requires an approved PRD;
- a story requires at least one technical document, and all of them approved;
- a `feature` story also requires all functional documents of its domain to be approved; the documents of the rules it cites in other domains count too, whatever its kind.

There is no "modified" status: changes are computed from fingerprints (short hashes).

- An element's fingerprint covers its text only, whitespace normalized: not its identifier, status or sources.
- `approve()` records the fingerprint of the body and, for a functional document, of the needs it cites. Approving again updates them.
- `story.start()` records the fingerprints of the rules in `covers`. `mark_as_done()` refuses if one has changed: call `fail()`, `reset()` and `start()` to work on the current version.
- An active rule is **covered** if an unfinished story cites it, or if a done story (archived or not) cites it with the current fingerprint.
- If a rule becomes obsolete under an unfinished story, `fail()` the story if it is in progress, move the rule from `covers` to `removes` and `project.write()` the story.

## Public API

One class for each kind of file, one class for the elements inside them, one way to write.

| Class | File | Fields |
|---|---|---|
| `PrdDoc` | `prd.md` | `problem`, `users`, `needs`, `out_of_scope`, `constraints`, `success_criteria`, optional `art_direction` |
| `FunctionalDoc` | `fonctionnel/**/*.md` | `domain`, `prefix`, `context`, `journey`, `rules`, `error_cases`, `out_of_scope`; `name` of the file in a split domain |
| `TechnicalDoc` | `technique/*.md` | `stack`, `data_model`, `api`, `structure`, `conventions`, `tests`, `decisions`, all optional; `name` of the file, `technique` by default |
| `StoryDoc` | `backlog/**/*.md` | `domain`, `title`, `sentence`, `criteria`, optional `notes` and `out_of_scope`; `kind`, `covers`, `removes`, `depends_on`, `touches`, `uses`, `id` |
| `ArtDirectionDoc` | `artistique/direction.md` | `mood`, `references`, `palette`, `shapes`, `lighting`, `typography`, `animation`, `sound`, `generation`, `forbidden`, all optional |
| `AssetDoc` | `artistique/inventaire/*.md` | `assets`; `name` of the file, `assets` by default |
| `Element` | a need, a rule or an asset | `text`, `id`, `status`, `sources`, `spec` (of an asset), `group` (the heading above it) |

These objects are plain values: changing one changes no file until `project.write()`. They keep what they have read: read them again (`project.prd`, `project.story(id)`) to see what others have written.

```python
prd = project.write(PrdDoc(
    problem="...", users={"Joueur": "Joue une partie."},
    needs={"Propriétés": ["Un joueur peut acheter une case libre."],   # becomes PRD-01
           "Prison": ["Un joueur peut aller en prison."]},             # becomes PRD-02
    out_of_scope=["Jeu en ligne"], constraints=[], success_criteria=["..."],
))
prd.approve()

doc = project.write(FunctionalDoc(
    domain="proprietes", prefix="PROP", context="...", journey=["..."],
    rules=[Element("Le loyer double.", sources=["PRD-01"])],           # becomes PROP-01
    error_cases=[], out_of_scope=[],
))
doc.approve()
project.write(TechnicalDoc(stack=["Python"], decisions={"SQLite": "Un seul fichier."})).approve()

story = project.write(StoryDoc(
    domain="proprietes", title="Payer le loyer", sentence="En tant que joueur, je ...",
    criteria=["Le loyer payé est doublé."], covers=["PROP-01"],
))

doc.element("PROP-01").text = "Le loyer triple."                       # change
doc.rules.append(Element("La banque paie.", sources=["PRD-01"]))       # add
project.write(doc).approve()
```

### Project

| Call | Behavior |
|------|----------|
| `create_or_get_project(name) -> Project` | Create the project, or return the existing one |
| `project.name`, `project.path` | Name and folder of the project |
| `project.write(doc)` | Save a document or a story, and return the same object, which then holds what its file holds |
| `project.prd`, `project.art_direction` | The document, or `None` |
| `project.functional_docs`, `.technical_docs`, `.asset_docs` | Documents, without the generated indexes |
| `project.needs`, `.rules`, `.assets` | Elements of the whole project |
| `project.stories`, `project.story(id)` | Stories, archived ones included |
| `project.available_stories` | `todo` stories whose dependencies are all `done` |
| `project.next_id(prefix)` | Next number for `"PRD"`, `"PROP"` or `"PROP-S"`, counting every identifier met in a file, even obsolete, archived, malformed or merely cited |
| `project.check(stage="all")` | List of `CheckProblem`, see Control |
| `project.matrix()` | Needs with their rules; rules with their stories and coverage |
| `project.write_matrix()` | Regenerate `matrice.json`, the indexes and, with an artistic branch, the manifest and its placeholders |
| `project.impact(id)` | `documents`, `rules`, `stories` and, with an artistic branch, `assets` that depend on a need, a rule or an asset, directly or not |
| `project.lock()` | Context manager grouping several calls, see Concurrency |

`project.write()`:

- creates a file for a new object, and replaces its own for an object that was read or written before. A `StoryDoc` without `id` is created; with an `id` it replaces a story that is `todo` or `failed`;
- gives the next free identifiers to the new elements and stories;
- ignores `status`, which only changes through `approve()`, `start()` and so on;
- generates the whole file: ticks of a story's criteria and unusual spacing are not kept;
- refuses what would drop an element, break the document around a text, cite something unknown or skip a step of the order above. A malformed file must be repaired or deleted by hand before it can be replaced.

### Documents and stories

| Call | Behavior |
|------|----------|
| `doc.title`, `doc.status`, `doc.body`, `doc.path`, `doc.file` | Content and place. `title` defaults to the project, domain or file name |
| `doc.elements`, `doc.element(id)` | The needs, rules or assets of a document, whatever its class |
| `doc.other` | Sections that the class does not know, by heading. `""` is the text under the title, and the heading of the elements holds the text above them |
| `doc.is_approved` | Whether the approval still holds; `doc.status` is only what the header says |
| `doc.approve()` | Approve the file. Raises `DocumentFormatError` for a duplicate identifier, `UnknownIdentifierError` for an unknown source |
| `story.start()`, `.fail(reason)`, `.reset()`, `.mark_as_done()` | Life cycle. `start()` requires all dependencies to be done |
| `story.archive()` | Move a done story to `backlog/archive/`, content unchanged. Its `domain` is then `None` |
| `story.is_done`, `.is_archived`, `.last_failure` | Where the story stands. To know whether it is done, use `is_done` |
| `story.context()` | Markdown for the developer agent: the story, the functional documents of its domain without obsolete elements, the technical documents. Also quotes the rules of `removes`, the documents of rules cited from other domains and the last failure |
| `obj.to_markdown()`, `Class.from_markdown(text)` | Text of the whole file, header included, and the reverse. For an `Element`, its definition |

`approve()`, `context()` and the life cycle act on the file as it is now: they take the current status from it, and raise `WorkflowError` if the rest is not what the object holds.

### Values of the fields

- **Content** (every section except the elements) is a text written as is, a list (bullets) or a dictionary from heading to content, `""` being the text above the first heading. The order is always the insertion order. `None` means that the file has no such section, `[]` that there is nothing to say.
- **Elements** are a list or a dictionary. Each one is an `Element`, a text or a dictionary of the fields of `Element`. A key is an identifier, or a heading that groups several elements. They are always read back as a list of `Element`, with the heading in `group`.
- An `Element` read from a file also has `file` and `line`. `element.fingerprint` and `element.is_active` are computed.
- The heading of each section is in its class (`documents.py`, `stories.py`).

`from agentic_project import *` is used by clients: add to `__all__` only what is useful, under unambiguous names.

## Control

`check()` writes nothing and returns objects with `severity`, `code`, `id`, `file`, `line` and `message`, errors first. It works in steps: as long as a file is malformed, only the malformed files are reported, all at once; then only the identifiers defined twice; then everything else. `line` is the one of an element or of a malformed line, 1 for a wrong value in a header, `None` otherwise. `stage` limits it to what must already exist: `prd`, `functional` (PRD, functional and technical documents, needs → rules), `art` (the same with the art direction and the inventories) or `all`. The artistic branch has its own codes, listed in its section.

| Error code | Meaning |
|---|---|
| `malformed-file`, `malformed-header`, `malformed-item`, `unclosed-code-block`, `unknown-status` | Unreadable file, header or line |
| `duplicate-id` | Identifier defined twice in the project |
| `prefix-conflict` | Domain with two prefixes, or prefix shared by two domains |
| `missing-document` | No PRD, or no technical document from the `functional` stage on |
| `unknown-id`, `wrong-link-type` | Link to nothing, or to the wrong kind of element |
| `modified-after-approval`, `need-changed` | Approval that no longer holds |
| `need-without-rule` | Active need served by no active rule |
| `rule-without-source`, `rule-without-active-source` | Rule serving no need, or active rule serving only obsolete ones |
| `rule-without-story` | Active rule covered by no story |
| `stale-rule` | Rule implemented only in a former version |
| `rule-not-removed` | Obsolete rule already implemented, that no story removes |
| `reactivated-rule` | Rule active again after a done story removed it: it needs a new identifier |
| `feature-without-rule` | `feature` story citing no rule |
| `covers-obsolete-rule`, `removes-active-rule` | Unfinished story contradicting a rule's status |
| `unknown-dependency`, `dependency-cycle` | Broken story dependencies |

| Warning code | Meaning |
|---|---|
| `partly-obsolete-sources` | Active rule with some obsolete needs |
| `foreign-prefix` | Rule whose prefix is not its file's |
| `unknown-document` | `touches` of an unfinished story naming no technical document |
| `large-rule` | Rule cited by more than 5 stories |
| `large-document` | Functional file with more than 20 active rules |
| `technical-story` | Lists each `technical` story, so that it hides no invention |

`matrice.json` is sorted and contains no date or file path: splitting a domain into several files gives the same bytes. Coverage is `covered`, `uncovered`, `stale` or `reactivated` for an active rule, `obsolete` or `unremoved` for an obsolete one. `matrix()`, `write_matrix()` and `impact()` raise `DocumentFormatError` on a malformed project rather than hide elements.

## Artistic branch

Optional. It is active if the PRD has a section "Intention artistique" (`PrdDoc.art_direction`) or if `artistique/` exists. Otherwise a project has the same controls, the same `matrice.json` and no additional folder.

Principles added to the five above:

1. **The application only knows identifiers.** It asks the manifest for `ART-12`, never for a file name, so that developers do not wait for the assets.
2. **Only an accepted asset replaces the former one.** Files under review never reach the manifest.
3. **The library measures, it does not judge.** Beauty, consistency of style and sound quality belong to a reviewer.

**The approval of `direction.md` and of its references is the moment planned for a human validation, before the assets are produced in series.** The library cannot tell who calls `approve()`: the orchestrator must ask a person.

### Inventory

```markdown
- **ART-12** [active] (PROP-01, PRD-04): Pion du joueur, vu de dessus.
  - type: image
  - format: png
  - size: 256x64
  - grid: 4x1
  - alpha: true
  - variants: rouge, bleu
```

Same syntax as rules. An asset cites at least one rule or need. The indented `- key: value` lines are its **specification**; an unknown key or a wrong value is an error at the line of the asset. The fingerprint covers the text and the specification.

| Type | Formats | Own keys |
|---|---|---|
| `image` | png, jpg, webp, svg | `size` (of the file, at most 16384 a side), `grid` (columns x rows, must divide the size), `alpha` |
| `sound`, `music` | wav, ogg, mp3 | `duration` (minimum-maximum in seconds, at most 3600), `loop` |
| `model` | glb | `max_triangles` |
| `font` | ttf, otf, woff2 | |

`type` and `format` are required. `max_kb` (of 1024 bytes) and `variants` apply to every type. With `variants`, one file per variant. `loop` is an instruction passed on to the generator and to the application, never measured. In Python, `element.spec` holds typed values (`(256, 64)`, `True`, `("rouge", "bleu")`); typed values and texts are both accepted.

### Stories and order

- An `asset` story (domain `artistique`, `ART-S01`) cites in `covers` at least one asset and only assets. It has no `removes` and no `uses`.
- `feature` and `technical` stories cite in `uses` the assets that their code shows or plays, and in `removes` the obsolete assets whose use they remove, never an asset in `covers`.
- Writing or approving the direction requires an approved PRD. Writing or approving an inventory also requires an approved direction, and approving it the approval of the functional documents of the rules it cites.
- An asset story requires an approved direction, approved inventories for its assets and approved technical documents. A story with assets in `uses` or `removes` requires their inventories to be approved.
- The approval of the direction covers its body and each file of `references/` (hidden files are ignored). The approval of an inventory covers the needs and rules it cites.

### Delivery and acceptance

1. `project.deliver_asset()` requires exactly one asset story `in_progress` covering the asset, started on its current version. It raises `AssetRejectedError`, with every reason in `reasons`, or copies the files to `en_attente/{ID}/`. Delivering again replaces the pending files.
2. A reviewer looks at `project.pending_files(id)`.
3. `story.mark_as_done()` requires, for each asset of `covers`, an unaltered pending delivery of this story, made for the current specification and the current direction. It copies the files, sets the story to `done`, then empties the pending folder. After an interruption, call it again.
4. `story.fail()` keeps the pending files for the next agent, and `story.context()` gives their paths. They stay deliverable as they are after `reset()` and `start()`: always review before `mark_as_done()`.

`fiche.md` keeps `id`, `story`, `files` (name and SHA-256 per variant), `properties` (the specification as delivered), `spec` and `direction` (fingerprints at the time of the delivery), `origin` (`generated`, `made`, `licensed`), `license`, optional `tool`, `model` and `seed`, and the prompt or notes as its body.

When the text of the direction changes, each accepted asset gets a warning, until a new asset story covers it or `project.confirm_direction(id)` is called after a review. A replaced reference voids the approval of the direction, but does not question accepted assets.

Files are untrusted: at most 128 MB, read with the standard library, content checked against the format, truncated files refused. An SVG with a DOCTYPE, a script or an external link is refused, and so is a GLB that refers to another file. `alpha` in an svg and `duration` in an mp3 are not measured: `unchecked-property` says so.

### Manifest

```json
{"ART-12": {"type": "image", "files": {"bleu": "ART-12/bleu.png", "rouge": "ART-12/rouge.png"},
            "size": [256, 64], "grid": [4, 1], "placeholder": false}}
```

- Paths are relative to the manifest. Without variants, the only key of `files` is `default`.
- It holds the active assets, and the obsolete ones that a done story uses, until a removal story is **done** (`asset-not-removed` goes away as soon as this story exists).
- It describes the file that is served: after a change of specification, the former size, grid and variants stay until the new files are accepted.
- An asset or a new variant without accepted file points to a placeholder, and `placeholder` is then `true`. Its format may differ from the final one: PNG of one colour, silent WAV, GLB cube. A font has none and its `files` is empty.
- `write_matrix()` and `export_assets()` regenerate it; accepting an asset does not.

### API

Documents and asset stories are written like the others. The files have calls of their own:

| Call | Behavior |
|---|---|
| `project.deliver_asset(id, files, *, origin, license, tool=None, model=None, seed=None, prompt="")` | `files` is a path, or a dictionary from variant to path. Returns the pending files |
| `project.pending_files(id)`, `project.asset_files(id)` | Pending and accepted files, paths by variant. Empty if there are none |
| `project.asset_record(id)` | Content of `fiche.md` of the accepted files as a dictionary, with its body under `prompt`, or `None` |
| `project.confirm_direction(id)` | Record, after a review, that the accepted files suit the current direction |
| `project.export_assets(destination)` | Copy an up-to-date manifest and its files to the application. Deletes only files cited by the manifest that was there. Refuses altered files |

```python
project.write(ArtDirectionDoc(mood="Jouet en bois.", palette=["rouge #c0392b"])).approve()  # a person decides
project.write(AssetDoc(name="pions", assets=[Element(
    "Pion du joueur, vu de dessus.", sources=["PROP-01"],
    spec={"type": "image", "format": "png", "size": (256, 64), "variants": ["rouge", "bleu"]},
)])).approve()
story = project.write(StoryDoc(kind="asset", title="Dessiner les pions", sentence="...",
                               criteria=["Fond transparent."], covers=["ART-01"]))
story.start()
project.deliver_asset("ART-01", {"rouge": "/tmp/r.png", "bleu": "/tmp/b.png"},
                      origin="generated", license="CC0", tool="...")
story.mark_as_done()  # after a review of project.pending_files("ART-01")
project.export_assets("../jeu/assets")
```

### Control

| Error code | Meaning |
|---|---|
| `missing-document` | No direction or no inventory although the branch is active |
| `reference-changed`, `rule-changed` | Approval that no longer holds, besides `modified-after-approval` and `need-changed` |
| `asset-without-source`, `asset-without-active-source` | Asset serving nothing, or active asset serving only obsolete elements |
| `asset-without-story`, `stale-asset` | Active asset that no story makes, or made only in a former version |
| `asset-not-removed` | Obsolete asset used by a done story, that no story removes |
| `reactivated-asset` | Asset active again after a done story removed it: it needs a new identifier |
| `covers-obsolete-asset`, `uses-obsolete-asset`, `removes-active-asset` | Unfinished story contradicting an asset's status |
| `asset-story-without-asset`, `asset-story-links` | Asset story citing no asset, or having `removes` or `uses`. A rule in its `covers`, or an asset in the `covers` of another story, is a `wrong-link-type` |
| `asset-file-missing`, `asset-file-modified` | Accepted file or record missing, or file changed since its acceptance |
| `unfinished-acceptance` | Files installed by a story that is not done: call `mark_as_done()` again |

| Warning code | Meaning |
|---|---|
| `unused-asset` | Active asset that no story cites in `uses` |
| `outdated-direction` | Asset made for a former version of the direction |
| `unchecked-property` | Property asked for, that this format does not let measure |
| `partly-obsolete-sources` | Active asset with some obsolete sources |
| `large-document` | Inventory with more than 40 active assets |

With an active branch, the matrix has a key `assets` (`status`, `sources`, `coverage`, `stories`, `used_by`, `removed_by`). The `matrix` command also lists the **active rules without asset**. This is no problem in itself, but it is where a reviewer looks for something forgotten.

## Command line

```
python -m agentic_project check  <project> [--stage prd|functional|art|all] [--json]
python -m agentic_project matrix <project>        # writes matrice.json and the indexes, prints a table
python -m agentic_project impact <project> <ID>
```

`matrix` also writes the manifest of the assets and its placeholders when there is an artistic branch.

Exit codes: 0 without errors (warnings allowed), 1 if the project has errors, 2 for a wrong command, an unknown project or an unknown identifier. No command ever creates a project.

## Persistence rule

Every modification must be written to the persisted files (`project.json` or the Markdown files of the document chain) immediately, with `write_atomic`. In-memory state must never diverge from disk.

## Concurrency

Each project has one lock, shared by the threads and processes of a machine (`locking.py`). Every call that writes, or that reads several files, holds it: parallel calls never lose a change, give the same identifier twice, or see a half-done operation. Projects do not block each other. The operating system frees the lock if its owner dies.

A new method that reads then writes, or reads several files, must be decorated with `@locked`. The same thread can take the lock again, so locked methods can call each other.

What a single call cannot protect:

- **A write based on an earlier read** must be grouped by the caller:

  ```python
  with project.lock():
      prd = project.prd
      prd.needs.append(Element("Un joueur peut vendre une case."))
      project.write(prd)
  ```

- **Two workers picking the same story**: `start()` succeeds for one and raises `WorkflowError` for the others, which should pick another story.
- **Files edited directly**, without the library, ignore the lock.

Hold `lock()` for the time of a few calls, never while an agent works, and never across an `await`: coroutines of one thread count as the same owner. On Linux and macOS the lock is taken on the project's folder and leaves no file; on Windows it uses a `.lock` file in it. It does not protect a network folder used from several machines.

## Code map

| Module | Role |
|---|---|
| `project.py`, `storage.py` | `Project`, `project.json` validation and atomic writes |
| `documents.py`, `stories.py` | The classes for the files: fields, Markdown both ways, approval, story life cycle |
| `elements.py`, `specification.py` | Needs, rules and assets; specification of an asset, and files against it |
| `markdown.py`, `headers.py`, `identifiers.py`, `layout.py` | Markdown from Python values and back, YAML headers with their schemas, identifier syntax, file names |
| `writing.py`, `workflow.py` | `project.write()`; required order, approvals and links |
| `snapshot.py` | The whole project as it is now, each kind of file read once |
| `check.py`, `coverage.py`, `matrix.py`, `context.py` | Control, coverage, matrix with indexes and impact, text for agents |
| `assets.py`, `manifest.py`, `placeholders.py`, `formats/` | Delivery and acceptance with `fiche.md`, manifest and export, placeholders, reading of media files |
| `errors.py`, `locking.py`, `cli.py`, `__main__.py` | Errors and `CheckProblem`, lock between threads and processes, command line |

Run the tests with `pip install -e ".[test]" && pytest`. CI covers Python 3.10 to 3.13. Runtime dependencies: `jsonschema` and `PyYAML` (`safe_load` only).

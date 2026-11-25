import re
import shutil
from pathlib import Path

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from finkit.tmdlread import (
    Column,
    Model,
    Permission,
    Role,
    Table,
    check_roles,
    check_unique,
    parse_head,
    parse_role,
    read_model,
)

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"

TEXT = """role Clerk
	modelPermission: read

	tablePermission DimAccount = [role] = "AP_CONTROL" || [role] = "CASH"

	tablePermission 'DimVendor' = FALSE()

"""


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=re.escape(message))


def test_parse_role_by_hand() -> None:
    assert parse_role(TEXT, "Clerk.tmdl") == Role(
        "Clerk",
        (
            Permission("DimAccount", '[role] = "AP_CONTROL" || [role] = "CASH"'),
            Permission("DimVendor", "FALSE()"),
        ),
    )


def test_a_role_with_no_filter_is_read() -> None:
    assert parse_role("role All\n\tmodelPermission: read\n", "All.tmdl") == Role(
        "All", ()
    )


HEAD = "role R\n\tmodelPermission: read\n"
BAD_FILTER = "x.tmdl: line 3: filter is outside the grammar: "


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "x.tmdl: line 1: expected a role line"),
        ("table R\n", "x.tmdl: line 1: expected a role line"),
        ("role 'My Role'\n", "x.tmdl: line 1: expected a role line"),
        ("role 1R\n", "x.tmdl: line 1: expected a role line"),
        ("role R \n", "x.tmdl: line 1: expected a role line"),
        ("﻿role R\n", "x.tmdl: line 1: expected a role line"),
        ("role R", "x.tmdl: line 2: expected modelPermission: read"),
        ("role R\n", "x.tmdl: line 2: expected modelPermission: read"),
        ("role R\n\n", "x.tmdl: line 2: expected modelPermission: read"),
        (
            "role R\n\tmodelPermission: readRefresh\n",
            "x.tmdl: line 2: expected modelPermission: read",
        ),
        (
            "role R\n\tmodelPermission: administrator\n",
            "x.tmdl: line 2: expected modelPermission: read",
        ),
        (
            "role R\n\ttablePermission T = FALSE()\n\tmodelPermission: read\n",
            "x.tmdl: line 2: expected modelPermission: read",
        ),
        (HEAD + "\tmodelPermission: read\n", "x.tmdl: line 3: unexpected text"),
        (HEAD + "\tannotation PBI_Id = 1\n", "x.tmdl: line 3: unexpected text"),
        (HEAD + "\tlineageTag: x\n", "x.tmdl: line 3: unexpected text"),
        (HEAD + "\tmember 'a@example.com'\n", "x.tmdl: line 3: unexpected text"),
        (HEAD + "\t// note\n", "x.tmdl: line 3: unexpected text"),
        (HEAD + "tablePermission T = FALSE()\n", "x.tmdl: line 3: unexpected text"),
        (HEAD + "\t\ttablePermission T = FALSE()\n", "x.tmdl: line 3: unexpected text"),
        (HEAD + "\ttablePermission T =\n", "x.tmdl: line 3: unexpected text"),
        (HEAD + "\ttablePermission T\n", "x.tmdl: line 3: unexpected text"),
        (HEAD + "\ttablePermission A B = FALSE()\n", "x.tmdl: line 3: unexpected text"),
        (
            HEAD + "\n\ttablePermission T = FALSE()\n\t\tmetadataPermission: none\n",
            "x.tmdl: line 5: unexpected text",
        ),
        (
            HEAD + "\n\ttablePermission T = FALSE()\n\t\t\t|| TRUE()\n",
            "x.tmdl: line 5: unexpected text",
        ),
        (HEAD + "\ttablePermission T = TRUE()\n", BAD_FILTER + "'TRUE()'"),
        (HEAD + "\ttablePermission T = FALSE() \n", BAD_FILTER + "'FALSE() '"),
        (
            HEAD + "\ttablePermission T = [a] = USERPRINCIPALNAME()\n",
            BAD_FILTER + "'[a] = USERPRINCIPALNAME()'",
        ),
        (
            HEAD + '\ttablePermission T = [a] = "1"\r\n',
            BAD_FILTER + "'[a] = \"1\"\\r'",
        ),
    ],
)
def test_parse_role_refuses_other_forms(text: str, message: str) -> None:
    with fails(message):
        parse_role(text, "x.tmdl")


def test_a_filter_spread_over_lines_is_refused() -> None:
    text = HEAD + '\n\ttablePermission T =\n\t\t\t[a] = "1"\n'
    with fails("x.tmdl: line 4: unexpected text"):
        parse_role(text, "x.tmdl")


PIECES = st.sampled_from(
    [
        "role R",
        "\tmodelPermission: read",
        "\ttablePermission T = FALSE()",
        '\ttablePermission T = [a] = "1"',
        "\ttablePermission T = [a]",
        "",
        "\t",
        "x",
    ]
)


STARTS = st.sampled_from(["", "role R\n", HEAD])
RANDOM_ROLES = st.tuples(STARTS, st.lists(PIECES, max_size=6).map("\n".join)).map(
    "".join
) | st.text(max_size=80)


@given(RANDOM_ROLES)
def test_parse_role_returns_or_raises_value_error(text: str) -> None:
    try:
        role = parse_role(text, "x.tmdl")
    except ValueError as e:
        event(str(e).split(": ")[2][:22])
        return
    event(f"read {min(len(role.permissions), 2)}")
    assert role.name == "R"


def copy_model(tmp_path: Path) -> Path:
    target = tmp_path / "definition"
    shutil.copytree(DEFINITION, target)
    if (target / "roles").exists():
        shutil.rmtree(target / "roles")
    path = target / "model.tmdl"
    lines = path.read_text(encoding="utf-8").split("\n")
    kept = [x for x in lines if not x.startswith("ref role ")]
    path.write_text("\n".join(kept), encoding="utf-8")
    return target


def add_role(target: Path, name: str, text: str) -> None:
    (target / "roles").mkdir(exist_ok=True)
    (target / "roles" / f"{name}.tmdl").write_text(text, encoding="utf-8")
    with (target / "model.tmdl").open("a", encoding="utf-8") as f:
        f.write(f"ref role {name}\n")


def test_a_model_without_a_roles_folder_has_no_roles(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    assert not (target / "roles").exists()
    assert read_model(target).roles == ()


def test_read_model_reads_role_files_in_name_order(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    add_role(target, "Clerk", TEXT)
    add_role(target, "All", "role All\n\tmodelPermission: read\n")
    (target / "roles" / "notes.txt").write_text("not read", encoding="utf-8")
    roles = read_model(target).roles
    assert [r.name for r in roles] == ["All", "Clerk"]
    assert roles[1] == parse_role(TEXT, "Clerk.tmdl")


def test_windows_line_ends_in_a_role_file_are_read(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    add_role(target, "Clerk", TEXT.replace("\n", "\r\n"))
    assert read_model(target).roles == (parse_role(TEXT, "Clerk.tmdl"),)


def test_role_files_and_ref_lines_must_agree(tmp_path: Path) -> None:
    message = "model.tmdl: the ref role lines differ from the role files"
    target = copy_model(tmp_path / "a")
    add_role(target, "Clerk", TEXT)
    (target / "roles" / "Clerk.tmdl").unlink()
    with fails(message):
        read_model(target)
    target = copy_model(tmp_path / "b")
    (target / "roles").mkdir()
    (target / "roles" / "Clerk.tmdl").write_text(TEXT, encoding="utf-8")
    with fails(message):
        read_model(target)
    target = copy_model(tmp_path / "c")
    add_role(target, "Clerk", TEXT)
    add_role(target, "Clerk", TEXT)
    with fails(message):
        read_model(target)


def test_a_ref_role_line_is_refused_in_the_database_file() -> None:
    with fails("database.tmdl: line 2: unexpected text"):
        parse_head("database D\nref role R\n", "database.tmdl", "database")
    assert parse_head("model M\nref role R\nref table T\n", "model.tmdl", "model") == (
        (),
        ("T",),
        ("R",),
    )


def test_the_role_name_must_match_the_file_name(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    add_role(target, "Other", TEXT)
    with fails("Other.tmdl: role name 'Clerk' differs"):
        read_model(target)


def test_a_roles_path_that_is_a_file_is_refused(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    (target / "roles").write_text("x", encoding="utf-8")
    with fails("roles: could not list the folder (Not a directory)"):
        read_model(target)


def test_a_linked_or_broken_role_file_is_refused(tmp_path: Path) -> None:
    target = copy_model(tmp_path / "a")
    add_role(target, "Clerk", TEXT)
    outside = tmp_path / "outside.tmdl"
    outside.write_text(TEXT, encoding="utf-8")
    (target / "roles" / "Clerk.tmdl").unlink()
    (target / "roles" / "Clerk.tmdl").symlink_to(outside)
    with fails("Clerk.tmdl: is a symbolic link, not read"):
        read_model(target)
    target = copy_model(tmp_path / "b")
    add_role(target, "Clerk", TEXT)
    (target / "roles" / "Clerk.tmdl").write_bytes(b"role Clerk\n\xff\n")
    with fails("Clerk.tmdl: not valid UTF-8"):
        read_model(target)
    target = copy_model(tmp_path / "c")
    (target / "roles").mkdir()
    (target / "roles" / "Clerk.tmdl").mkdir()
    with fails("Clerk.tmdl: not a regular file"):
        read_model(target)


def test_extra_blank_lines_after_the_read_line_are_accepted() -> None:
    text = "role R\n\tmodelPermission: read\n\n\n\ttablePermission T = FALSE()\n\n"
    assert parse_role(text, "R.tmdl") == Role("R", (Permission("T", "FALSE()"),))


def role_text(table: str, rule: str) -> str:
    return f"role R\n\tmodelPermission: read\n\n\ttablePermission {table} = {rule}\n"


@pytest.mark.parametrize(
    ("table", "rule", "message"),
    [
        ("DimNone", "FALSE()", "role 'R': table 'DimNone' is not in the model"),
        ("dimaccount", "FALSE()", "role 'R': table 'dimaccount' is not in the model"),
        (
            "DimAccount",
            '[role] = "CASH" && [rol] = "CASH"',
            "role 'R': column 'DimAccount.rol' is not in the model",
        ),
        (
            "DimAccount",
            '[Role] = "CASH"',
            "role 'R': column 'DimAccount.Role' is not in the model",
        ),
        (
            "DimVendor",
            '[customer_name] = "x"',
            "role 'R': column 'DimVendor.customer_name' is not in the model",
        ),
        (
            "FactGL",
            '[je_id] = "1" || [amount_cents] = "1"',
            "role 'R': column 'FactGL.amount_cents' is not a text column",
        ),
        (
            "FactGL",
            '[posting_date] = "2025"',
            "role 'R': column 'FactGL.posting_date' is not a text column",
        ),
        (
            "FactGL",
            '[Actual] = "1"',
            "role 'R': column 'FactGL.Actual' is not in the model",
        ),
    ],
)
def test_read_model_refuses_names_the_model_does_not_have(
    tmp_path: Path, table: str, rule: str, message: str
) -> None:
    target = copy_model(tmp_path)
    add_role(target, "R", role_text(table, rule))
    with fails(message):
        read_model(target)


def test_two_filters_on_one_table_are_refused(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    text = role_text("DimVendor", "FALSE()") + "\ttablePermission DimVendor = FALSE()\n"
    add_role(target, "R", text)
    with fails("role 'R': table 'DimVendor' appears twice"):
        read_model(target)


T = Table("T", (Column("a", "string", ""), Column("n", "int64", "")), ())


def test_check_roles_on_models_built_in_code() -> None:
    check_roles(Model((T,), (), roles=(Role("R", (Permission("T", '[a] = "1"'),)),)))
    with fails("role 'R': column 'T.n' is not a text column"):
        check_roles(
            Model((T,), (), roles=(Role("R", (Permission("T", '[n] = "1"'),)),))
        )
    with fails("filter is outside the grammar: '[a] > 1'"):
        check_roles(Model((T,), (), roles=(Role("R", (Permission("T", "[a] > 1"),)),)))
    with fails("model: role 'R' appears twice"):
        check_unique(Model((T,), (), roles=(Role("R", ()), Role("R", ()))))


def test_hostile_names_are_cut_and_escaped() -> None:
    name = "\x1b‮" + "N" * 200
    role = Role(name, (Permission(name, "FALSE()"),))
    with fails(": table ") as caught:
        check_roles(Model((T,), (), roles=(role,)))
    message = str(caught.value)
    shown = "'\\x1b\\u202e" + "N" * 78 + "'"
    assert message == f"role {shown}: table {shown} is not in the model"


@settings(max_examples=40)
@given(text=RANDOM_ROLES)
def test_read_model_with_a_random_role_file_raises_only_value_error(
    text: str, tmp_path_factory: pytest.TempPathFactory
) -> None:
    target = copy_model(tmp_path_factory.mktemp("roles"))
    (target / "roles").mkdir()
    (target / "roles" / "R.tmdl").write_bytes(text.encode("utf-8", "surrogatepass"))
    with (target / "model.tmdl").open("a", encoding="utf-8") as f:
        f.write("ref role R\n")
    try:
        model = read_model(target)
    except ValueError as e:
        event(str(e)[:30])
        return
    event("read")
    assert [r.name for r in model.roles] == ["R"]

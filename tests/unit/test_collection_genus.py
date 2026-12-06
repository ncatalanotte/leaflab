import pytest

from leaflab.collection_records import collection_genus


@pytest.mark.parametrize(
    ("species", "nickname", "expected"),
    [
        ("A. Sulawesi", "Green Tag", "Alocasia"),
        ("A. Macrorrhizos", "Elephant Ear", "Alocasia"),
        ("A. Clarinervium", "", "Anthurium"),
        ("anthurium veitchii", "", "Anthurium"),
        ("M. Deliciosa", "", "Monstera"),
        ("Philodendron hederaceum", "", "Philodendron"),
        ("A. unfamiliar", "Alocasia Blue Tag", "Alocasia"),
        ("A. unfamiliar", "Blue Tag", "Other plants"),
    ],
)
def test_collection_genus_normalizes_supported_abbreviations(
    species, nickname, expected
):
    assert collection_genus(species, nickname) == expected

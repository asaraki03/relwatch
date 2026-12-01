from datetime import UTC, datetime

import pytest

from relwatch.domain.errors import ValidationError
from relwatch.domain.queries import MAX_PAGE_SIZE, ReleaseFilter, check_page_size


def test_rejects_inverted_date_range() -> None:
    with pytest.raises(ValidationError):
        ReleaseFilter(
            published_from=datetime(2026, 2, 1, tzinfo=UTC),
            published_to=datetime(2026, 1, 1, tzinfo=UTC),
        )


@pytest.mark.parametrize("limit", [0, -1, MAX_PAGE_SIZE + 1])
def test_page_size_bounds(limit: int) -> None:
    with pytest.raises(ValidationError):
        check_page_size(limit)


def test_page_size_ok() -> None:
    assert check_page_size(MAX_PAGE_SIZE) == MAX_PAGE_SIZE

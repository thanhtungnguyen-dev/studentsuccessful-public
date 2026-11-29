from unittest.mock import Mock

import pytest

from backend.app.core.unit_of_work import UnitOfWork


def test_uncommitted_work_rolls_back_and_closes():
    session = Mock()
    with UnitOfWork(lambda: session):
        pass
    session.rollback.assert_called_once()
    session.close.assert_called_once()


def test_commit_closes_without_redundant_rollback():
    session = Mock()
    with UnitOfWork(lambda: session) as uow:
        uow.commit()
    session.commit.assert_called_once()
    session.rollback.assert_not_called()
    session.close.assert_called_once()


def test_rollback_failure_does_not_leak_session():
    session = Mock()
    session.rollback.side_effect = RuntimeError("fixture failure")
    with pytest.raises(RuntimeError, match="fixture failure"):
        with UnitOfWork(lambda: session):
            pass
    session.close.assert_called_once()

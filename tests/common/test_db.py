from unittest.mock import MagicMock, patch

from common.db import get_db_context


@patch("common.db.SessionLocal")
def test_get_db_context(mock_session_local):
    # Setup mock session
    mock_session = MagicMock()
    mock_session_local.return_value = mock_session

    # Test context manager
    with get_db_context() as session:
        assert session == mock_session
    
    # Verify commit and close
    mock_session.commit.assert_called_once()
    mock_session.close.assert_called_once()


@patch("common.db.SessionLocal")
def test_get_db_context_exception(mock_session_local):
    # Setup mock session
    mock_session = MagicMock()
    mock_session_local.return_value = mock_session

    # Test exception handling
    try:
        with get_db_context() as _:
            raise ValueError("Test error")
    except ValueError:
        pass
    
    # Verify rollback and close
    mock_session.rollback.assert_called_once()
    mock_session.close.assert_called_once()

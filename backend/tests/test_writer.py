import json
from unittest.mock import Mock

import pytest
from app import writer
from app.models import Log


def test_ack_only_after_write(monkeypatch):
    bus = Mock()
    row = Log(service="qa", level="WARN", message="logged").normalized()
    bus.xrange.return_value = [("1-0", {"batch": json.dumps([row])})]
    monkeypatch.setattr(writer.db, "bus", bus)
    query = Mock(side_effect=RuntimeError)
    monkeypatch.setattr(writer.db, "query", query)
    with pytest.raises(RuntimeError):
        writer.write_once()
    bus.xdel.assert_not_called()
    query.side_effect = None
    assert writer.write_once() == 1
    assert query.call_args.kwargs["rows"] == [row]
    bus.xdel.assert_called_once_with(writer.db.STREAM, "1-0")

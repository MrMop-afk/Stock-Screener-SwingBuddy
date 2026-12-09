"""Check how Yahoo failures are reported. yfinance is faked, so no network."""
import pytest
import yfinance as yf
from yfinance.exceptions import YFPricesMissingError

from swingbuddy.data import download_yahoo


def fake_ticker(error):
    class Fake:
        def __init__(self, symbol):
            pass

        def history(self, **kwargs):
            raise error

    return Fake


def test_no_prices_means_missing(monkeypatch):
    monkeypatch.setattr(yf, "Ticker", fake_ticker(YFPricesMissingError("X", "")))
    assert download_yahoo("X", "2020-01-01") is None


def test_broken_download_is_an_error(monkeypatch):
    monkeypatch.setattr(yf, "Ticker", fake_ticker(ConnectionError("offline")))
    with pytest.raises(ConnectionError):
        download_yahoo("X", "2020-01-01")

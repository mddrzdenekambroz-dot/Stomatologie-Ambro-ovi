"""Validate the administrator's purchase draft. Nothing is sent to a supplier."""
from urllib.parse import urlsplit

import prices
from shared_ops import valid_ean


def validate_cart(rows):
    invalid = 'Zkontrolujte položky v košíku kliniky.'
    if type(rows) is not list or len(rows) > 200:
        raise ValueError(invalid)
    seen = set()
    for row in rows:
        if type(row) is not dict or set(row) != {
            'ean', 'shop', 'name', 'qty', 'price', 'currency', 'url', 'checked'
        }:
            raise ValueError(invalid)
        if any(type(row[k]) is not str for k in ('shop', 'name', 'currency', 'url', 'checked')):
            raise ValueError(invalid)
        key = row['shop'], row['ean']
        if (row['shop'] not in prices.SEARCH_LINKS or not valid_ean(row['ean'])
                or key in seen or not 1 <= len(row['name'].strip()) <= 240
                or len(row['name']) > 240 or len(row['checked']) > 48
                or type(row['qty']) is not int or not 1 <= row['qty'] <= 999999):
            raise ValueError(invalid)
        seen.add(key)
        # Manual offers may link to product paths the price scraper cannot parse.
        # These links are only opened by the user. The server never fetches them.
        if row['url']:
            url = urlsplit(row['url'])
            host = urlsplit(prices.SEARCH_LINKS[row['shop']]).netloc.removeprefix('www.')
            if (url.scheme != 'https' or url.netloc.lower() not in (host, 'www.' + host)
                    or len(row['url']) > 1600 or not row['url'].isprintable()):
                raise ValueError(invalid)
        if row['price'] is None:
            if row['currency'] or row['checked']:
                raise ValueError(invalid)
        elif (type(row['price']) not in (int, float) or not 0 < row['price'] < 100000000
              or row['currency'] not in ('CZK', 'EUR', 'PLN')):
            raise ValueError(invalid)

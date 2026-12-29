"""Company reporting identity. Store INR in crore and other currencies in millions."""
from functools import lru_cache

import pycountry
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCALES = {'units': 1, 'thousands': 1000, 'lakhs': 100000, 'millions': 1000000,
          'crores': 10000000, 'billions': 1000000000}


@lru_cache(maxsize=1)
def currencies():
    return {item.alpha_3 for item in pycountry.currencies} - {'XXX', 'XTS'}


def unit(currency):
    return 'crores' if currency == 'INR' else 'millions'


class CompanyCreate(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    symbol: str = Field(min_length=1, max_length=24, pattern=r'^[A-Za-z0-9&._-]+$')
    sector: str = Field(min_length=1, max_length=80)
    exchange: str = Field(default='IN', pattern=r'^[A-Za-z0-9._-]{1,16}$')
    currency: str = Field(default='INR', pattern=r'^[A-Za-z]{3}$')

    @field_validator('currency', 'exchange', 'symbol')
    @classmethod
    def upper(cls, value):
        return value.upper()

    @model_validator(mode='after')
    def validate_identity(self):
        if self.currency not in currencies():
            raise ValueError('Choose a valid ISO currency.')
        if self.exchange in ('IN', 'NSE', 'BSE') and self.currency != 'INR':
            raise ValueError('Choose a non-Indian venue for this reporting currency.')
        if len(self.key) > 24:
            raise ValueError('Ticker and exchange together must fit 24 characters.')
        return self

    @property
    def key(self):
        # Keep the existing unique symbol column and backward compatibility with Indian holdings.
        return self.symbol if self.exchange in ('IN', 'NSE', 'BSE') else f'{self.symbol}@{self.exchange}'

    def values(self):
        return self.model_dump() | {'symbol': self.key}

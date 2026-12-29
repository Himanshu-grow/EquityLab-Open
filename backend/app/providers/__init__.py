"""Financial filing providers. Add an adapter to the registry to support a taxonomy."""
from .xbrl import BSEProvider, NSEProvider

PROVIDERS = {provider.key: provider() for provider in (NSEProvider, BSEProvider)}

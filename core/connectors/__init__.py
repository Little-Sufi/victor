"""Native REST fallbacks and connectors for VICTOR SaaS integrations."""
from .stripe_connector import StripeConnector
from .meta_ads_connector import MetaAdsConnector

__all__ = ["StripeConnector", "MetaAdsConnector"]

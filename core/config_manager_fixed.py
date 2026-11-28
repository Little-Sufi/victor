from __future__ import annotations

import json
import os
import re
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger( victor.config_manager)

class ConfigManager:
    "Dynamically manages and updates VICTOR environment variables, API keys, 
 and configuration files. Supports dynamic parameter fetching from user-specified sources.

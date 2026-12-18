# <anchor7 module="pm_toolkit.__init__" layer="application" domain="workspace" classifiers="LAYER-APPLICATION, DOMAIN-WORKSPACE" summary="Пакет локального рабочего пространства PM Toolkit и точка сборки проектных модулей.">
#   <invariant id="INV-FOUNDATION-PACKAGE-001" requirement="REQ-FOUNDATION-001" checks="EXP-PACKAGE-001" proof="log" logs="workspace.loaded">EXP-PACKAGE-001 проектное пространство доступно через отдельный модуль продукта</invariant>
# </anchor7>
"""PM Toolkit application package."""

__version__ = "0.9"

import logging

logging.getLogger(__name__).debug("workspace.loaded")

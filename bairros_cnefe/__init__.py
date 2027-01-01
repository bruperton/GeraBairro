def classFactory(iface):
    from .plugin import BairrosPlugin
    return BairrosPlugin(iface)

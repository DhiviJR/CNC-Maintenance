from django.conf import settings

def feature_flags(request):
    """
    Exposes feature toggles to all templates.
    Allows easy hiding/showing of QR Scanner, FANUC FOCAS, and Production Dashboard modules.
    """
    return {
        'ENABLE_QR_SCANNER': getattr(settings, 'ENABLE_QR_SCANNER', False),
        'ENABLE_FANUC_FOCAS': getattr(settings, 'ENABLE_FANUC_FOCAS', False),
        'ENABLE_PRODUCTION_DASHBOARD': getattr(settings, 'ENABLE_PRODUCTION_DASHBOARD', False),
    }

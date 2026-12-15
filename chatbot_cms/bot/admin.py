from django.contrib import admin
from bot.models import (
    ApiAuditLog,
    ApiClientKey,
    BotConfiguracion,
    ContenidoInstitucional,
    ConversacionBot,
    DerivacionTicket,
    EncuestaSatisfaccion,
    MensajeBot,
    ObraSocialEstado,
    OperadorPerfil,
    Socio,
)

admin.site.register(OperadorPerfil)
admin.site.register(ApiClientKey)
admin.site.register(Socio)
admin.site.register(ContenidoInstitucional)
admin.site.register(ObraSocialEstado)
admin.site.register(BotConfiguracion)
admin.site.register(ConversacionBot)
admin.site.register(MensajeBot)
admin.site.register(DerivacionTicket)
admin.site.register(EncuestaSatisfaccion)
admin.site.register(ApiAuditLog)

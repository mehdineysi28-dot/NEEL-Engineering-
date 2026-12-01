from django.contrib import admin

from .models import SpeechJob


@admin.register(SpeechJob)
class SpeechJobAdmin(admin.ModelAdmin):
    list_display = ("title", "voice", "status", "duration", "processing_time", "created_at")
    list_filter = ("status", "voice")
    search_fields = ("text",)
    readonly_fields = ("normalized_text", "duration", "processing_time", "created_at", "finished_at")

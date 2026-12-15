from django.contrib import admin

from .models import Transcription


@admin.register(Transcription)
class TranscriptionAdmin(admin.ModelAdmin):
    list_display = ("id", "original_name", "status", "duration_display",
                    "word_count", "model_size", "created_at")
    list_filter = ("status", "model_size")
    search_fields = ("original_name", "text")
    readonly_fields = ("created_at", "finished_at", "processing_time")

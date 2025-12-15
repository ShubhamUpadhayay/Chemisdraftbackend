from django.core.management.base import BaseCommand
from django.utils import timezone
from django.conf import settings
from chemisdraft_core.models import UploadedFile
import os
import logging

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Clean up expired PDF files and update database records'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be deleted without actually deleting',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        
        if dry_run:
            self.stdout.write(self.style.WARNING('DRY RUN MODE - No files will be deleted'))
        
        # Find expired files
        expired_files = UploadedFile.objects.filter(
            expires_at__lt=timezone.now(),
            status__in=['uploaded', 'completed', 'failed']
        )
        
        deleted_count = 0
        error_count = 0
        
        for uploaded_file in expired_files:
            try:
                file_path = uploaded_file.file.path
                
                if dry_run:
                    self.stdout.write(f'Would delete: {file_path}')
                    self.stdout.write(f'Would update status for: {uploaded_file.original_filename}')
                else:
                    # Delete physical file
                    if os.path.exists(file_path):
                        os.remove(file_path)
                        self.stdout.write(f'Deleted file: {file_path}')
                    
                    # Update database record
                    uploaded_file.status = 'expired'
                    uploaded_file.file = None  # Clear file field
                    uploaded_file.save()
                    
                    self.stdout.write(
                        self.style.SUCCESS(f'Expired: {uploaded_file.original_filename}')
                    )
                
                deleted_count += 1
                
            except Exception as e:
                error_count += 1
                self.stdout.write(
                    self.style.ERROR(f'Error processing {uploaded_file.original_filename}: {str(e)}')
                )
                logger.error(f'Error cleaning up file {uploaded_file.id}: {str(e)}')
        
        if dry_run:
            self.stdout.write(
                self.style.WARNING(f'DRY RUN: Would process {deleted_count} files')
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(f'Successfully processed {deleted_count} expired files')
            )
        
        if error_count > 0:
            self.stdout.write(
                self.style.ERROR(f'Encountered {error_count} errors during cleanup')
            )

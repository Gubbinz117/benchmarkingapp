from allauth.mfa.models import Authenticator
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User


class Command(BaseCommand):
    help = "Remove someone's two-step sign-in, when no administrator can do it under People."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, username, **options):
        user = User.objects.filter(username=username).first()
        if not user:
            raise CommandError(f"There is no account called {username}.")
        Authenticator.objects.filter(user=user).delete()
        self.stdout.write(f"{username} can now sign in with only their password.")

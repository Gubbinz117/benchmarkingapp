from .models import User


class SignedIn:
    """For tests: sign in as an administrator first."""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create(username="tester", is_staff=True)
        self.client.force_login(self.user)

from django import forms
from django.conf import settings
from django.contrib.auth.forms import UserCreationForm
from django.utils.crypto import constant_time_compare

from .models import User


class SetupForm(UserCreationForm):
    class Meta:
        model = User
        fields = ["username"]


class FirstPersonForm(SetupForm):
    code = forms.CharField(label="Setup code", help_text="The SETUP_CODE set on the server.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not settings.SETUP_CODE:
            del self.fields["code"]

    def clean_code(self):
        if not constant_time_compare(self.cleaned_data["code"], settings.SETUP_CODE):
            raise forms.ValidationError("That isn't the setup code.")


class PersonForm(SetupForm):
    email = forms.EmailField(
        required=False,
        help_text="Optional. They get a link to confirm it, and can then reset their own password.",
    )
    is_staff = forms.BooleanField(
        label="Administrator",
        required=False,
        help_text="Can add people and change the column mappings everyone shares.",
    )

    class Meta(SetupForm.Meta):
        fields = ["username", "email", "is_staff"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not settings.EMAIL_ENABLED:
            del self.fields["email"]

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = ""  # set once they confirm it
        if commit:
            user.save()
        return user


class AskForm(forms.Form):
    """Asking for an account. `website` is a trap for bots: people never see it."""

    username = forms.CharField(max_length=150, help_text="Letters, numbers and @ . + - _ only.")
    email = forms.EmailField(required=False)
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput, strip=False)
    password2 = forms.CharField(label="Password again", widget=forms.PasswordInput, strip=False)
    note = forms.CharField(
        label="Who you are",
        max_length=300,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="So an administrator knows to approve you: your name, team or council.",
    )
    website = forms.CharField(required=False, label="Leave this empty")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if settings.EMAIL_ENABLED:
            self.fields["email"].required = True
            self.fields["email"].help_text = "We'll send a link to confirm it."
        else:
            del self.fields["email"]

    def clean_username(self):
        from django.contrib.auth.validators import UnicodeUsernameValidator

        from .models import AccountRequest

        name = self.cleaned_data["username"].strip()
        UnicodeUsernameValidator()(name)
        if (
            User.objects.filter(username__iexact=name).exists()
            or AccountRequest.objects.filter(username__iexact=name).exists()
        ):
            raise forms.ValidationError("That username is taken. Choose another.")
        return name

    def clean(self):
        from django.contrib.auth import password_validation

        data = super().clean()
        if data.get("website"):
            raise forms.ValidationError("Something went wrong. Try again.")
        first, second = data.get("password1"), data.get("password2")
        if first and second and first != second:
            self.add_error("password2", "The two passwords don't match.")
        elif first:
            probe = User(username=data.get("username", ""), email=data.get("email", ""))
            try:
                password_validation.validate_password(first, probe)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return data


class EmailForm(forms.Form):
    email = forms.EmailField(label="New email address")
    password = forms.CharField(
        label="Your password",
        widget=forms.PasswordInput,
        strip=False,
        help_text="So nobody else can change it while you're signed in.",
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password(self):
        if not self.user.check_password(self.cleaned_data["password"]):
            raise forms.ValidationError("That isn't your password.")
        return self.cleaned_data["password"]

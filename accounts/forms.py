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
    is_staff = forms.BooleanField(
        label="Administrator",
        required=False,
        help_text="Can add people and change the column mappings everyone shares.",
    )

    class Meta(SetupForm.Meta):
        fields = ["username", "is_staff"]

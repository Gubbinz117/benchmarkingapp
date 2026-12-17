from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import User


class SetupForm(UserCreationForm):
    class Meta:
        model = User
        fields = ["username"]


class PersonForm(SetupForm):
    is_staff = forms.BooleanField(
        label="Administrator",
        required=False,
        help_text="Can add people and change the column mappings everyone shares.",
    )

    class Meta(SetupForm.Meta):
        fields = ["username", "is_staff"]

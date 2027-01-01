from unittest import mock

from django.forms import fields
from django.test import TestCase

from constance.forms import ConstanceForm


class TestForm(TestCase):
    def test_form_field_types(self):
        f = ConstanceForm({})

        self.assertIsInstance(f.fields["INT_VALUE"], fields.IntegerField)
        self.assertIsInstance(f.fields["BOOL_VALUE"], fields.BooleanField)
        self.assertIsInstance(f.fields["STRING_VALUE"], fields.CharField)
        self.assertIsInstance(f.fields["DECIMAL_VALUE"], fields.DecimalField)
        self.assertIsInstance(f.fields["DATETIME_VALUE"], fields.SplitDateTimeField)
        self.assertIsInstance(f.fields["TIMEDELTA_VALUE"], fields.DurationField)
        self.assertIsInstance(f.fields["FLOAT_VALUE"], fields.FloatField)
        self.assertIsInstance(f.fields["DATE_VALUE"], fields.DateField)
        self.assertIsInstance(f.fields["TIME_VALUE"], fields.TimeField)

        # from CONSTANCE_ADDITIONAL_FIELDS
        self.assertIsInstance(f.fields["CHOICE_VALUE"], fields.ChoiceField)
        self.assertIsInstance(f.fields["EMAIL_VALUE"], fields.EmailField)

    @mock.patch("constance.forms.messages.warning")
    def test_read_only_form_does_not_disable_later_editable_form(self, _mock_warning):
        read_only_request = mock.Mock()
        read_only_request.user.has_perm.return_value = False
        editable_request = mock.Mock()
        editable_request.user.has_perm.return_value = True

        read_only_form = ConstanceForm({}, request=read_only_request)
        editable_form = ConstanceForm({}, request=editable_request)

        self.assertTrue(read_only_form.fields["INT_VALUE"].disabled)
        self.assertFalse(editable_form.fields["INT_VALUE"].disabled)

    @mock.patch(
        "constance.settings.CONFIG",
        {
            "SITE_NAME": ("", "site name"),
            "TAGLINE": ("", "tagline"),
        },
    )
    def test_version_distinguishes_values_with_same_concatenation(self):
        original = ConstanceForm(initial={"SITE_NAME": "ab", "TAGLINE": "c"})
        same = ConstanceForm(initial={"SITE_NAME": "ab", "TAGLINE": "c"})
        changed = ConstanceForm(initial={"SITE_NAME": "a", "TAGLINE": "bc"})

        self.assertEqual(original.initial["version"], same.initial["version"])
        self.assertNotEqual(original.initial["version"], changed.initial["version"])

        data = {
            "SITE_NAME": "ab",
            "TAGLINE": "c",
            "version": original.initial["version"],
        }
        with mock.patch("constance.settings.CONFIG_FIELDSETS", None):
            self.assertTrue(ConstanceForm(initial=original.initial, data=data).is_valid())
            stale = ConstanceForm(initial={"SITE_NAME": "a", "TAGLINE": "bc"}, data=data)
            self.assertFalse(stale.is_valid())
            self.assertIn("version", stale.errors)

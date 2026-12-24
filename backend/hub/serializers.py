from django.contrib.auth.models import User
from rest_framework import serializers

from .models import (
    HubAlert,
    HubDocument,
    HubForm,
    HubFormSubmission,
    HubLeaveApproval,
    HubNotification,
    HubNotificationEmail,
    HubNotifyPrefs,
    HubResourceFolder,
    HubTrainingMaterial,
    HubUser,
    HubVisit,
    LockInBonus,
    PendingLockIn,
)


class HubUserSerializer(serializers.ModelSerializer):
    workDays = serializers.DecimalField(
        source="work_days",
        max_digits=8,
        decimal_places=2,
        required=False,
        allow_null=True,
    )
    jobberId = serializers.CharField(
        source="jobber_id", required=False, allow_blank=True, default=""
    )
    ghlId = serializers.CharField(
        source="ghl_id", required=False, allow_blank=True, default=""
    )
    regularRate = serializers.DecimalField(
        source="regular_rate",
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True,
    )
    driveTimeRate = serializers.DecimalField(
        source="drive_time_rate",
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True,
    )
    fcRate = serializers.DecimalField(
        source="fc_rate",
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True,
    )
    trRate = serializers.DecimalField(
        source="tr_rate",
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True,
    )
    suppliesDeduction = serializers.DecimalField(
        source="supplies_deduction",
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True,
    )
    contractorPercent = serializers.DecimalField(
        source="contractor_percent",
        max_digits=5,
        decimal_places=2,
        min_value=0,
        max_value=100,
        required=False,
        allow_null=True,
    )
    canChangeContractorPay = serializers.BooleanField(
        source="can_change_contractor_pay", required=False
    )
    canApproveLeave = serializers.BooleanField(source="can_approve_leave", required=False)
    canSendAnnouncements = serializers.BooleanField(
        source="can_send_announcements", required=False
    )
    passwordConfigured = serializers.BooleanField(
        source="password_configured", read_only=True
    )
    pictureThumb = serializers.CharField(
        source="picture_thumb", read_only=True, allow_blank=True, default=""
    )
    hireDate = serializers.DateField(
        source="hire_date", required=False, allow_null=True
    )
    availableVacationDays = serializers.DecimalField(
        source="available_vacation_days",
        max_digits=6,
        decimal_places=1,
        required=False,
    )

    # Pay / integration fields — admin only in API responses
    _ADMIN_ONLY_FIELDS = (
        "regularRate",
        "driveTimeRate",
        "fcRate",
        "trRate",
        "suppliesDeduction",
        "contractorPercent",
        "canChangeContractorPay",
        "canApproveLeave",
        "canSendAnnouncements",
        "jobberId",
        "ghlId",
    )
    # Changing these needs the contractor-pay permission, not just admin.
    _PAY_FIELDS = ("contractor_percent", "can_change_contractor_pay")

    class Meta:
        model = HubUser
        fields = [
            "id",
            "name",
            "email",
            "phone",
            "role",
            "status",
            "sectors",
            "workDays",
            "picture",
            "pictureThumb",
            "position",
            "jobberId",
            "ghlId",
            "regularRate",
            "driveTimeRate",
            "fcRate",
            "trRate",
            "suppliesDeduction",
            "contractorPercent",
            "canChangeContractorPay",
            "canApproveLeave",
            "canSendAnnouncements",
            "passwordConfigured",
            "hireDate",
            "availableVacationDays",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "passwordConfigured", "created_at", "updated_at"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request is not None:
            from .permissions import user_is_hub_admin, user_is_hub_display

            if user_is_hub_display(request.user):
                for key in (
                    "jobberId",
                    "ghlId",
                    "suppliesDeduction",
                    "contractorPercent",
                    "canChangeContractorPay",
                    "canApproveLeave",
                    "canSendAnnouncements",
                ):
                    data.pop(key, None)
                for key in ("email", "phone", "hireDate", "availableVacationDays"):
                    data.pop(key, None)
                return data

            if not user_is_hub_admin(request.user):
                profile = getattr(request.user, "hub_profile", None)
                is_self = bool(profile and str(profile.id) == str(instance.id))
                # Integration IDs never leave the admin API.
                data.pop("jobberId", None)
                data.pop("ghlId", None)
                if is_self:
                    # Own pay rates are needed to read personal payroll totals.
                    data.pop("suppliesDeduction", None)
                    data.pop("canChangeContractorPay", None)
                else:
                    for key in self._ADMIN_ONLY_FIELDS:
                        data.pop(key, None)
                    for key in ("email", "phone", "hireDate", "availableVacationDays"):
                        data.pop(key, None)
        return data

    def _apply_picture_thumb(self, validated_data):
        if "picture" not in validated_data:
            return
        from .services.pictures import picture_thumb

        validated_data["picture_thumb"] = picture_thumb(
            validated_data.get("picture") or ""
        )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        defaults = {"contractor_percent": None, "can_change_contractor_pay": False}
        self.pay_changes = [
            (field, old, attrs[field])
            for field in self._PAY_FIELDS
            if field in attrs
            and attrs[field] != (old := getattr(self.instance, field, defaults[field]))
        ]
        request = self.context.get("request")
        if self.pay_changes and request is not None:
            from .permissions import user_can_change_contractor_pay

            if not user_can_change_contractor_pay(request.user):
                raise serializers.ValidationError(
                    {"contractorPercent": "Only admins allowed to change contractor pay can change this."}
                )
        if "can_send_announcements" in attrs and request is not None and attrs[
            "can_send_announcements"
        ] != getattr(self.instance, "can_send_announcements", False):
            from .permissions import user_can_send_announcements

            if not user_can_send_announcements(request.user):
                raise serializers.ValidationError(
                    {"canSendAnnouncements": "Only admins who can send announcements can change this."}
                )
            if not attrs["can_send_announcements"] and self.instance is not None:
                # Never switch off the last one: nobody could turn it back on.
                others = HubUser.objects.filter(
                    role=HubUser.Role.ADMIN,
                    status=HubUser.Status.ACTIVE,
                    can_send_announcements=True,
                ).exclude(pk=self.instance.pk)
                if not others.exists():
                    raise serializers.ValidationError(
                        {"canSendAnnouncements": "At least one admin must be able to send announcements."}
                    )
        return attrs

    def create(self, validated_data):
        self._apply_picture_thumb(validated_data)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        self._apply_picture_thumb(validated_data)
        return super().update(instance, validated_data)


class HubUserListSerializer(HubUserSerializer):
    """List payload without full photos — those can be 1MB+ in production.

    pictureThumb is a small JPEG (or the original URL) so avatars still render.
    """

    class Meta(HubUserSerializer.Meta):
        fields = [f for f in HubUserSerializer.Meta.fields if f != "picture"]


class HubUserDirectorySerializer(serializers.ModelSerializer):
    """Public form picker: names, photos, and role (so forms can hide admins)."""

    class Meta:
        model = HubUser
        fields = ["id", "name", "picture", "role"]
        read_only_fields = fields


class HubFormSerializer(serializers.ModelSerializer):
    extraFields = serializers.JSONField(source="extra_fields", required=False)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = HubForm
        fields = [
            "id",
            "name",
            "description",
            "url",
            "slug",
            "status",
            "fields",
            "extraFields",
            "createdAt",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "createdAt"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Frontend store shape
        data["extraFields"] = instance.extra_fields or []
        data["createdAt"] = instance.created_at.isoformat() if instance.created_at else None
        return data


class HubFormSubmissionSerializer(serializers.ModelSerializer):
    formId = serializers.UUIDField(source="form_id", required=False)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    answers = serializers.JSONField(required=False)

    class Meta:
        model = HubFormSubmission
        fields = ["id", "formId", "answers", "createdAt", "created_at"]
        read_only_fields = ["id", "created_at", "createdAt"]

    def create(self, validated_data):
        form_id = validated_data.pop("form_id", None)
        if not form_id:
            raise serializers.ValidationError({"formId": "This field is required."})
        form = HubForm.objects.get(pk=form_id)
        return HubFormSubmission.objects.create(form=form, **validated_data)

    def update(self, instance, validated_data):
        validated_data.pop("form_id", None)
        if "answers" in validated_data:
            instance.answers = validated_data["answers"]
        instance.save()
        return instance

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "formId": str(instance.form_id),
            "answers": instance.answers or {},
            "createdAt": instance.created_at.isoformat() if instance.created_at else None,
        }


class HubLeaveApprovalSerializer(serializers.ModelSerializer):
    submission_id = serializers.UUIDField(read_only=True)
    vacation_summary = serializers.SerializerMethodField()
    affected_visits = serializers.SerializerMethodField()

    class Meta:
        model = HubLeaveApproval
        fields = [
            "submission_id",
            "status",
            "decided_at",
            "jobber_task_id",
            "jobber_task_synced_at",
            "jobber_sync_error",
            "vacation_days_deducted",
            "vacation_summary",
            "affected_visits",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "submission_id",
            "jobber_task_id",
            "jobber_task_synced_at",
            "jobber_sync_error",
            "vacation_days_deducted",
            "vacation_summary",
            "affected_visits",
            "created_at",
            "updated_at",
        ]

    def get_affected_visits(self, obj):
        """Only while a decision is still useful: pending or approved requests."""
        from .services.leave_request import affected_visits_for_parsed, parse_leave_submission

        if obj.status == HubLeaveApproval.Status.REJECTED:
            return []
        try:
            return affected_visits_for_parsed(parse_leave_submission(obj.submission))
        except Exception:
            return []

    def get_vacation_summary(self, obj):
        from .services.leave_request import parse_leave_submission, vacation_summary_for_parsed

        try:
            parsed = parse_leave_submission(obj.submission)
            return vacation_summary_for_parsed(parsed)
        except Exception:
            return None


class HubNotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = HubNotification
        fields = [
            "id",
            "type",
            "title",
            "body",
            "link",
            "payload",
            "read_at",
            "created_at",
        ]
        read_only_fields = fields

    def to_representation(self, instance):
        from .services.notify import serialize_notification

        return serialize_notification(instance)


class HubTrainingMaterialSerializer(serializers.ModelSerializer):
    folder_id = serializers.UUIDField(allow_null=True, required=False)
    folder_name = serializers.SerializerMethodField()

    class Meta:
        model = HubTrainingMaterial
        fields = [
            "id",
            "title",
            "category",
            "folder_id",
            "folder_name",
            "description",
            "video_url",
            "visible_positions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "folder_name"]

    def get_folder_name(self, obj):
        return obj.folder.name if obj.folder_id else ""

    def to_internal_value(self, data):
        folder_id = data.get("folder_id", serializers.empty)
        ret = super().to_internal_value(
            {k: v for k, v in data.items() if k != "folder_id"}
        )
        if folder_id is serializers.empty:
            ret["_folder_id"] = serializers.empty
        elif folder_id in (None, ""):
            ret["_folder_id"] = None
        else:
            ret["_folder_id"] = folder_id
        return ret

    def _apply_folder(self, obj, folder_id):
        if folder_id is serializers.empty:
            return
        folder = (
            HubResourceFolder.objects.filter(pk=folder_id).first() if folder_id else None
        )
        obj.folder = folder
        obj.category = folder.name if folder else (obj.category or "")

    def create(self, validated_data):
        folder_id = validated_data.pop("_folder_id", serializers.empty)
        obj = HubTrainingMaterial(**validated_data)
        self._apply_folder(obj, folder_id)
        obj.save()
        return obj

    def update(self, instance, validated_data):
        folder_id = validated_data.pop("_folder_id", serializers.empty)
        for k, v in validated_data.items():
            setattr(instance, k, v)
        self._apply_folder(instance, folder_id)
        instance.save()
        return instance

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "title": instance.title,
            "category": instance.category,
            "folder_id": str(instance.folder_id) if instance.folder_id else None,
            "folder_name": instance.folder.name if instance.folder_id else "",
            "description": instance.description,
            "video_url": instance.video_url,
            "visible_positions": instance.visible_positions or [],
            "created_at": instance.created_at.isoformat() if instance.created_at else None,
        }


class HubDocumentSerializer(serializers.ModelSerializer):
    folder_id = serializers.UUIDField(allow_null=True, required=False)

    class Meta:
        model = HubDocument
        fields = [
            "id",
            "title",
            "category",
            "folder_id",
            "description",
            "file_path",
            "file_name",
            "file_type",
            "file_size",
            "visible_positions",
            "allow_download",
            "allow_copy",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def to_internal_value(self, data):
        folder_id = data.get("folder_id", serializers.empty)
        ret = super().to_internal_value(
            {k: v for k, v in data.items() if k != "folder_id"}
        )
        if folder_id is serializers.empty:
            ret["_folder_id"] = serializers.empty
        elif folder_id in (None, ""):
            ret["_folder_id"] = None
        else:
            ret["_folder_id"] = folder_id
        return ret

    def _apply_folder(self, obj, folder_id):
        if folder_id is serializers.empty:
            return
        folder = (
            HubResourceFolder.objects.filter(pk=folder_id).first() if folder_id else None
        )
        obj.folder = folder
        obj.category = folder.name if folder else (obj.category or "")

    def create(self, validated_data):
        folder_id = validated_data.pop("_folder_id", serializers.empty)
        obj = HubDocument(**validated_data)
        self._apply_folder(obj, folder_id)
        obj.save()
        return obj

    def update(self, instance, validated_data):
        folder_id = validated_data.pop("_folder_id", serializers.empty)
        for k, v in validated_data.items():
            setattr(instance, k, v)
        self._apply_folder(instance, folder_id)
        instance.save()
        return instance

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "title": instance.title,
            "category": instance.category,
            "folder_id": str(instance.folder_id) if instance.folder_id else None,
            "folder_name": instance.folder.name if instance.folder_id else "",
            "description": instance.description,
            "file_path": instance.file_path,
            "file_name": instance.file_name,
            "file_type": instance.file_type,
            "file_size": instance.file_size,
            "visible_positions": instance.visible_positions or [],
            "allow_download": instance.allow_download,
            "allow_copy": instance.allow_copy,
            "created_at": instance.created_at.isoformat() if instance.created_at else None,
        }


class HubResourceFolderSerializer(serializers.ModelSerializer):
    class Meta:
        model = HubResourceFolder
        fields = [
            "id",
            "name",
            "kind",
            "sort_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class HubAlertSerializer(serializers.ModelSerializer):
    sortOrder = serializers.IntegerField(source="sort_order", required=False)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = HubAlert
        fields = [
            "id",
            "message",
            "active",
            "sortOrder",
            "createdAt",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "createdAt"]

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "message": instance.message,
            "active": instance.active,
            "sortOrder": instance.sort_order,
            "createdAt": instance.created_at.isoformat() if instance.created_at else None,
        }


class HubNotificationEmailSerializer(serializers.ModelSerializer):
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = HubNotificationEmail
        fields = ["id", "email", "phone", "label", "active", "createdAt", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at", "createdAt"]

    def validate_email(self, value):
        email = (value or "").strip().lower()
        if not email:
            raise serializers.ValidationError("Email is required.")
        qs = HubNotificationEmail.objects.filter(email__iexact=email)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("That email is already on the list.")
        return email

    def validate_phone(self, value):
        return (value or "").strip()

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "email": instance.email,
            "phone": instance.phone or "",
            "label": instance.label or "",
            "active": instance.active,
            "createdAt": instance.created_at.isoformat() if instance.created_at else None,
        }


class HubNotifyPrefsSerializer(serializers.ModelSerializer):
    class Meta:
        model = HubNotifyPrefs
        fields = ["channel"]

    def validate_channel(self, value):
        allowed = {c.value for c in HubNotifyPrefs.Channel}
        if value not in allowed:
            raise serializers.ValidationError("Use email, sms, or both.")
        return value


class RequestOtpSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=64)


class VerifyOtpSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=64)
    otp = serializers.CharField(max_length=6, min_length=6)


class PasswordLoginSerializer(serializers.Serializer):
    username = serializers.CharField(help_text="Email or username")
    password = serializers.CharField(write_only=True)


class GhlEmailLoginSerializer(serializers.Serializer):
    email = serializers.EmailField()


class SetPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    password_confirm = serializers.CharField(write_only=True)

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError(
                {"password_confirm": "Passwords do not match."}
            )
        return attrs


class MeUpdateSerializer(serializers.Serializer):
    email = serializers.EmailField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=64)


class MeSerializer(serializers.Serializer):
    userId = serializers.UUIDField()
    role = serializers.CharField()
    identifier = serializers.CharField()
    name = serializers.CharField()
    email = serializers.CharField()


class FileUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    prefix = serializers.CharField(required=False, default="submissions")
    bucket = serializers.ChoiceField(
        choices=["form-uploads", "hub-documents"],
        default="form-uploads",
        required=False,
    )


class HubVisitSerializer(serializers.ModelSerializer):
    technician_ids = serializers.SerializerMethodField()

    class Meta:
        model = HubVisit
        fields = [
            "id",
            "jobber_visit_id",
            "title",
            "client_jobber_id",
            "client_name",
            "jobber_job_id",
            "job_type",
            "start_at",
            "technician_ids",
            "created_at",
            "updated_at",
        ]

    def get_technician_ids(self, obj):
        return [str(u.id) for u in obj.technicians.all()]


class PendingLockInSerializer(serializers.ModelSerializer):
    class Meta:
        model = PendingLockIn
        fields = [
            "id",
            "quote_id",
            "client_jobber_id",
            "client_name",
            "recurring_jobber_job_id",
            "original_visit_ids",
            "quote_accepted",
            "locked_in",
            "locked_at",
            "quote_sent_at",
            "quote_approved_at",
            "frequency",
            "eligibility_expires_at",
            "expected_first_visit_at",
            "first_recurring_visit_id",
            "first_recurring_visit_at",
            "status",
            "expired_reason",
            "confirmation_sms_sent",
            "created_at",
            "updated_at",
        ]


class LockInBonusSerializer(serializers.ModelSerializer):
    technician_name = serializers.CharField(source="technician.name", read_only=True)
    client_name = serializers.CharField(source="pending.client_name", read_only=True)
    client_jobber_id = serializers.CharField(
        source="pending.client_jobber_id", read_only=True
    )
    frequency = serializers.CharField(source="pending.frequency", read_only=True)

    class Meta:
        model = LockInBonus
        fields = [
            "id",
            "pending",
            "technician",
            "technician_name",
            "client_name",
            "client_jobber_id",
            "frequency",
            "bonus_type",
            "status",
            "amount",
            "position_snapshot",
            "in_process_date",
            "confirmed_date",
            "bonus_confirmed",
            "bonus_paid",
            "paid_date",
            "payroll_reference",
            "potential_sms_sent",
            "confirmation_sms_sent",
            "created_at",
            "updated_at",
        ]

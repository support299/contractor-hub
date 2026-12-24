import uuid
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class HubUser(TimeStampedModel):
    class Role(models.TextChoices):
        EMPLOYEE = "employee", "Employee"
        CONTRACTOR = "contractor", "Contractor"
        ADMIN = "admin", "Admin"
        DISPLAY = "display", "Display (TV)"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    auth_user = models.OneToOneField(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hub_profile",
    )
    name = models.CharField(max_length=255)
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=64, blank=True, default="")
    role = models.CharField(
        max_length=32, choices=Role.choices, default=Role.EMPLOYEE
    )
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.ACTIVE
    )
    sectors = models.JSONField(default=list, blank=True)
    work_days = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True
    )
    picture = models.TextField(blank=True, default="")
    # Small JPEG data-URL (or the original URL) so lists can show avatars
    # without loading the full photo, which is often 1MB+ of base64.
    picture_thumb = models.TextField(blank=True, default="")
    position = models.CharField(max_length=128, blank=True, default="")
    jobber_id = models.CharField(max_length=128, blank=True, default="")
    ghl_id = models.CharField(max_length=128, blank=True, default="")
    hire_date = models.DateField(null=True, blank=True)
    available_vacation_days = models.DecimalField(
        max_digits=6, decimal_places=1, default=Decimal("0")
    )
    vacation_balance_reset_on = models.DateField(null=True, blank=True)
    regular_rate = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    drive_time_rate = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    fc_rate = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    tr_rate = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    supplies_deduction = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    # Contractors: % of a visit's price before tax (after discount). Peter sets it.
    contractor_percent = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    # Admins Peter trusts to change contractor pay (%, client rules, overrides, restocks).
    can_change_contractor_pay = models.BooleanField(default=False)
    # Non-admins (e.g. the office manager) allowed to approve or reject time off.
    can_approve_leave = models.BooleanField(default=False)
    # Admins Peter allows to send announcements (email/text/bell) to staff.
    can_send_announcements = models.BooleanField(default=False)
    # False until staff completes Set password (or admin seeds a password)
    password_configured = models.BooleanField(default=False)
    # Phone OTP (cleared after successful verify)
    otp_code = models.CharField(max_length=6, blank=True, null=True, default=None)
    otp_created_at = models.DateTimeField(blank=True, null=True, default=None)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["role"]),
            models.Index(fields=["status"]),
            models.Index(fields=["email"]),
            models.Index(fields=["jobber_id"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.role})"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        user = self.auth_user
        if not user:
            return
        is_admin = self.role == self.Role.ADMIN
        fields = []
        if user.is_staff != is_admin:
            user.is_staff = is_admin
            fields.append("is_staff")
        if not is_admin and user.is_superuser:
            user.is_superuser = False
            fields.append("is_superuser")
        if fields:
            user.save(update_fields=fields)


LOCK_IN_POSITION_AMOUNTS = {
    "team leader": 20,
    "cleaning specialist": 15,
    "cleaning technician": 10,
}

LOCK_IN_POSITION_ALIASES = {
    "team leader": "Team Leader",
    "teamleader": "Team Leader",
    "team lead": "Team Leader",
    "tl": "Team Leader",
    "cleaning specialist": "Cleaning Specialist",
    "specialist": "Cleaning Specialist",
    "cleaning technician": "Cleaning Technician",
    "technician": "Cleaning Technician",
    "tech": "Cleaning Technician",
}


def normalize_lock_in_position(raw: str) -> str:
    key = " ".join((raw or "").strip().lower().split())
    return LOCK_IN_POSITION_ALIASES.get(key, (raw or "").strip())


def lock_in_bonus_amount(raw_position: str):
    """Return (canonical_position, Decimal amount). Unknown position → amount 0."""
    canonical = normalize_lock_in_position(raw_position)
    key = " ".join(canonical.lower().split())
    amount = LOCK_IN_POSITION_AMOUNTS.get(key)
    if amount is None:
        return canonical, Decimal("0")
    return canonical, Decimal(amount)


class HubForm(TimeStampedModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    url = models.CharField(max_length=512, blank=True, default="")
    slug = models.SlugField(max_length=80, unique=True)
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.ACTIVE
    )
    fields = models.JSONField(default=list, blank=True)
    extra_fields = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.name


class HubFormSubmission(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    form = models.ForeignKey(
        HubForm, on_delete=models.CASCADE, related_name="submissions"
    )
    answers = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Submission {self.id} → {self.form.slug}"


class HubTipConfirmLog(models.Model):
    """Marks that tip-confirm automation already ran for this submission."""

    submission = models.OneToOneField(
        HubFormSubmission,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="tip_confirm_log",
    )
    ran_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-ran_at"]

    def __str__(self) -> str:
        return f"Tip confirm {self.submission_id}"


class HubLeaveApproval(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    submission = models.OneToOneField(
        HubFormSubmission,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="leave_approval",
    )
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.PENDING
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    jobber_task_id = models.CharField(max_length=255, blank=True, default="")
    jobber_task_synced_at = models.DateTimeField(null=True, blank=True)
    jobber_sync_error = models.TextField(blank=True, default="")
    vacation_days_deducted = models.DecimalField(
        max_digits=6, decimal_places=1, null=True, blank=True
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Leave {self.submission_id}: {self.status}"


class HubNotification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(
        HubUser,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    type = models.CharField(max_length=64)
    title = models.CharField(max_length=255)
    body = models.TextField()
    link = models.CharField(max_length=512, blank=True, default="")
    payload = models.JSONField(default=dict, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Idempotency for a given event (leave transition, submit, etc.)
    event_key = models.CharField(max_length=191, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["recipient", "read_at", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.type} → {self.recipient_id}"


class HubResourceFolder(TimeStampedModel):
    """Organizational folder for training materials and documents (replaces free-text categories)."""

    class Kind(models.TextChoices):
        TRAINING = "training", "Training"
        DOCUMENTS = "documents", "Documents"
        BOTH = "both", "Both"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=128)
    kind = models.CharField(max_length=32, choices=Kind.choices, default=Kind.BOTH)
    sort_order = models.IntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]
        unique_together = [("name", "kind")]

    def __str__(self) -> str:
        return self.name


class HubTrainingMaterial(TimeStampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    category = models.CharField(max_length=128, blank=True, default="")
    folder = models.ForeignKey(
        HubResourceFolder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="training_materials",
    )
    description = models.TextField(blank=True, default="")
    video_url = models.TextField(blank=True, default="")
    # Empty list = visible to all positions
    visible_positions = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title


class HubDocument(TimeStampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    category = models.CharField(max_length=128, blank=True, default="")
    folder = models.ForeignKey(
        HubResourceFolder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documents",
    )
    description = models.TextField(blank=True, default="")
    file_path = models.CharField(max_length=512, blank=True, default="")
    file_name = models.CharField(max_length=255, blank=True, default="")
    file_type = models.CharField(max_length=128, blank=True, default="")
    file_size = models.BigIntegerField(default=0)
    # Empty list = visible to all positions
    visible_positions = models.JSONField(default=list, blank=True)
    allow_download = models.BooleanField(default=True)
    # Soft copy deterrent for in-app viewers (not true DRM)
    allow_copy = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title


class HubAlert(TimeStampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message = models.TextField()
    active = models.BooleanField(default=True)
    sort_order = models.IntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "created_at"]

    def __str__(self) -> str:
        return self.message[:60]


class HubNotificationEmail(TimeStampedModel):
    """Office contacts for Hub alerts (leave, complaints) via GHL Conversations."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=64, blank=True, default="")
    label = models.CharField(max_length=128, blank=True, default="")
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["email"]

    def __str__(self) -> str:
        return self.email


class HubNotifyPrefs(models.Model):
    """Singleton: how staff/office alerts leave the Hub (in-app always)."""

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        SMS = "sms", "SMS"
        BOTH = "both", "Email and SMS"

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    channel = models.CharField(
        max_length=16, choices=Channel.choices, default=Channel.BOTH
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Hub notify prefs"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls) -> "HubNotifyPrefs":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self) -> str:
        return self.channel


class HubNotificationEmailLog(models.Model):
    """Idempotency for outbound GHL emails (one send per event + address)."""

    event_key = models.CharField(max_length=191)
    email = models.EmailField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event_key", "email"],
                name="hub_notify_email_log_event_email",
            )
        ]

    def __str__(self) -> str:
        return f"{self.event_key} → {self.email}"


class HubNotificationSmsLog(models.Model):
    """Idempotency for outbound GHL SMS (one send per event + phone/user)."""

    event_key = models.CharField(max_length=191)
    recipient_key = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event_key", "recipient_key"],
                name="hub_notify_sms_log_event_recipient",
            )
        ]

    def __str__(self) -> str:
        return f"{self.event_key} → {self.recipient_key}"


class HubVisit(TimeStampedModel):
    """Jobber visit persistence (replaces Airtable Visits for lock-in)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    jobber_visit_id = models.CharField(max_length=255, unique=True)
    title = models.CharField(max_length=512, blank=True, default="")
    client_jobber_id = models.CharField(max_length=255, blank=True, default="")
    client_name = models.CharField(max_length=255, blank=True, default="")
    jobber_job_id = models.CharField(max_length=255, blank=True, default="")
    job_type = models.CharField(max_length=64, blank=True, default="")
    start_at = models.DateTimeField(null=True, blank=True)
    technicians = models.ManyToManyField(
        HubUser, blank=True, related_name="jobber_visits"
    )

    class Meta:
        ordering = ["-start_at", "-created_at"]
        indexes = [
            models.Index(fields=["client_jobber_id"]),
            models.Index(fields=["jobber_job_id"]),
        ]

    def __str__(self) -> str:
        return self.jobber_visit_id


class PendingLockIn(TimeStampedModel):
    """Airtable Pending Quotes replacement."""

    class Status(models.TextChoices):
        IN_PROCESS = "in_process", "In Process"
        CONFIRMED = "confirmed", "Confirmed"
        EXPIRED = "expired", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    quote_id = models.CharField(max_length=255, unique=True)
    client_jobber_id = models.CharField(max_length=255, db_index=True)
    client_name = models.CharField(max_length=255, blank=True, default="")
    recurring_jobber_job_id = models.CharField(max_length=255, blank=True, default="")
    original_visit_ids = models.JSONField(default=list, blank=True)
    quote_accepted = models.BooleanField(default=True)
    locked_in = models.BooleanField(default=False)
    locked_at = models.DateTimeField(null=True, blank=True)
    quote_sent_at = models.DateTimeField(null=True, blank=True)
    quote_approved_at = models.DateTimeField(null=True, blank=True)
    frequency = models.CharField(max_length=64, blank=True, default="")
    eligibility_expires_at = models.DateTimeField(null=True, blank=True)
    expected_first_visit_at = models.DateTimeField(null=True, blank=True)
    first_recurring_visit_id = models.CharField(max_length=255, blank=True, default="")
    first_recurring_visit_at = models.DateTimeField(null=True, blank=True)
    technicians = models.ManyToManyField(
        HubUser, blank=True, related_name="pending_lock_ins"
    )
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.IN_PROCESS
    )
    expired_reason = models.CharField(max_length=255, blank=True, default="")
    confirmation_sms_sent = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["client_jobber_id", "locked_in"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self) -> str:
        return f"{self.client_name} quote {self.quote_id}"


class LockInBonus(TimeStampedModel):
    """Per-technician lock-in bonus (replaces Airtable Bonuses Locked-In rows)."""

    class Status(models.TextChoices):
        IN_PROCESS = "in_process", "In Process"
        CONFIRMED = "confirmed", "Confirmed"
        EXPIRED = "expired", "Expired"
        PAID = "paid", "Paid"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pending = models.ForeignKey(
        PendingLockIn, on_delete=models.CASCADE, related_name="bonuses"
    )
    technician = models.ForeignKey(
        HubUser, on_delete=models.PROTECT, related_name="lock_in_bonuses"
    )
    bonus_type = models.CharField(max_length=64, default="Locked-In")
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.IN_PROCESS
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    position_snapshot = models.CharField(max_length=128, blank=True, default="")
    in_process_date = models.DateTimeField(null=True, blank=True)
    confirmed_date = models.DateTimeField(null=True, blank=True)
    bonus_confirmed = models.BooleanField(default=False)
    bonus_paid = models.BooleanField(default=False)
    paid_date = models.DateTimeField(null=True, blank=True)
    payroll_reference = models.CharField(max_length=255, blank=True, default="")
    potential_sms_sent = models.BooleanField(default=False)
    confirmation_sms_sent = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        unique_together = [("pending", "technician")]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["technician", "status"]),
        ]

    def __str__(self) -> str:
        return f"{self.bonus_type} {self.status} {self.technician_id}"


class HubApiKey(TimeStampedModel):
    """Server-to-server API key for external dashboard / analytics consumers."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=128)
    # Prefix shown in admin; full secret is never stored (only key_hash).
    prefix = models.CharField(max_length=16, db_index=True)
    key_hash = models.CharField(max_length=64, unique=True)
    is_active = models.BooleanField(default=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hub_api_keys_created",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["is_active", "prefix"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.prefix}…)"


class GhlInternalAuth(TimeStampedModel):
    """Browser-session tokens for GHL internal APIs (backend.leadconnectorhq.com)."""

    location_id = models.CharField(max_length=100, unique=True)
    firebase_api_key = models.CharField(max_length=255, blank=True, default="")
    firebase_refresh_token = models.TextField(blank=True, default="")
    firebase_access_token = models.TextField(blank=True, default="")
    firebase_id_token = models.TextField(blank=True, default="")
    firebase_custom_token = models.TextField(blank=True, default="")
    leadconnector_bearer_token = models.TextField(blank=True, default="")
    access_token = models.TextField(blank=True, default="")
    expires_at = models.DateTimeField(null=True, blank=True)
    last_reviews_synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "GHL internal auth"

    def __str__(self) -> str:
        return f"GhlInternalAuth({self.location_id})"


class GhlGoogleReview(TimeStampedModel):
    """Cached Google reviews from GHL Reputation (source=247)."""

    ghl_id = models.CharField(max_length=64, unique=True)
    reviewer_name = models.CharField(max_length=255, blank=True, default="")
    comment = models.TextField(blank=True, default="")
    star_rating = models.PositiveSmallIntegerField(default=0)
    source = models.IntegerField(default=247)
    deleted = models.BooleanField(default=False)
    date_added = models.DateTimeField(null=True, blank=True)
    cleaners = models.ManyToManyField(
        HubUser,
        blank=True,
        related_name="google_reviews",
    )

    class Meta:
        ordering = ["-date_added"]
        indexes = [
            models.Index(fields=["source", "deleted", "star_rating", "date_added"]),
        ]

    def __str__(self) -> str:
        return f"{self.reviewer_name} ({self.star_rating})"


class HubWorkHours(TimeStampedModel):
    """Daily hours per employee (synced from Jobber timesheets or entered by hand).

    Overtime is not stored: it is derived per ISO week (over 40h) when exported.
    """

    class Source(models.TextChoices):
        MANUAL = "manual", "Manual"
        JOBBER = "jobber", "Jobber"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        HubUser, on_delete=models.CASCADE, related_name="work_hours"
    )
    work_date = models.DateField(db_index=True)
    regular_hours = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0")
    )
    drive_time_hours = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0")
    )
    # Jobber "General" timer with no job linked. Stored raw: the export counts it as
    # drive time for employee cleaners and as regular time for everyone else.
    general_hours = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0")
    )
    source = models.CharField(
        max_length=16, choices=Source.choices, default=Source.MANUAL
    )

    class Meta:
        ordering = ["-work_date", "employee__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "work_date"], name="uniq_work_hours_employee_day"
            )
        ]

    def __str__(self) -> str:
        return f"{self.employee_id} {self.work_date}"


class HubPayVisit(TimeStampedModel):
    """A Jobber visit with its billed amount, pushed nightly by service-creator for pay.

    Kept apart from HubVisit (lock-in), which other features count. Amounts come from
    the invoice when there is one (see amount_rule). The raw Jobber user ids are kept so
    the headcount used for pay includes people the Hub doesn't know; assignees holds
    the ones it does.
    """

    class AmountRule(models.TextChoices):
        INVOICE = "invoice", "Invoice"
        INVOICE_SHARE = "invoice_share", "Share of invoice"
        ESTIMATE = "estimate", "Estimate"
        JOB_PRICE = "job_price", "Job price"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    jobber_visit_id = models.CharField(max_length=128, unique=True)
    jobber_job_id = models.CharField(max_length=128, blank=True, default="")
    job_number = models.CharField(max_length=32, blank=True, default="")
    job_title = models.CharField(max_length=255, blank=True, default="")
    client_jobber_id = models.CharField(max_length=128, blank=True, default="", db_index=True)
    client_name = models.CharField(max_length=255, blank=True, default="")
    visit_date = models.DateField(db_index=True)
    status = models.CharField(max_length=16)
    completed_at = models.DateTimeField(null=True, blank=True)
    assigned_user_ids = models.JSONField(default=list, blank=True)
    assignees = models.ManyToManyField(HubUser, blank=True, related_name="pay_visits")
    visit_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    discount_share = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    tip_share = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    line_items_total = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    invoice_id = models.CharField(max_length=128, blank=True, default="")
    invoice_subtotal = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    invoice_discount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    invoice_tips = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    amount_rule = models.CharField(max_length=16, choices=AmountRule.choices)
    amount_is_estimate = models.BooleanField(default=False)
    amount_needs_review = models.BooleanField(default=False)
    internal = models.BooleanField(default=False)

    class Meta:
        ordering = ["-visit_date", "client_name"]

    def __str__(self) -> str:
        return f"{self.jobber_visit_id} {self.visit_date}"


class HubClientPayRule(TimeStampedModel):
    """How contractors are paid for one client: % of the visit price, or a fixed amount
    per visit. Clients without a rule use the contractor's %."""

    class Rule(models.TextChoices):
        PERCENT = "percent", "Percent of price"
        FIXED = "fixed", "Fixed amount per visit"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    client_jobber_id = models.CharField(max_length=128, unique=True)
    client_name = models.CharField(max_length=255, blank=True, default="")
    rule = models.CharField(max_length=16, choices=Rule.choices)
    fixed_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    note = models.TextField(blank=True, default="")
    changed_by = models.ForeignKey(
        HubUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["client_name"]


class HubPayOverride(TimeStampedModel):
    """An admin-set pay amount for one contractor on one visit (an agreed exception, or
    a manual amount for a visit with no price)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    visit = models.ForeignKey(HubPayVisit, on_delete=models.CASCADE, related_name="pay_overrides")
    contractor = models.ForeignKey(HubUser, on_delete=models.CASCADE, related_name="pay_overrides")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.TextField(blank=True, default="")
    changed_by = models.ForeignKey(
        HubUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["visit", "contractor"], name="uniq_pay_override")
        ]


class HubPayDeduction(TimeStampedModel):
    """A deduction entered by an admin (restock, car rental, other), taken from the pay
    week its date falls in. (The flat weekly supplies deduction comes from
    HubUser.supplies_deduction and isn't stored.)"""

    class Kind(models.TextChoices):
        RESTOCK = "restock", "Restock"
        CAR_RENTAL = "car_rental", "Car rental"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.RESTOCK)
    contractor = models.ForeignKey(HubUser, on_delete=models.CASCADE, related_name="pay_deductions")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    date = models.DateField(db_index=True)
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        HubUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-date"]


class HubPayWeek(TimeStampedModel):
    """A paid pay week (Sunday–Saturday). rows is the pay as it stood when marked paid;
    later changes never alter it (increases become HubPayAdjustment rows)."""

    week_start = models.DateField(primary_key=True)
    paid_at = models.DateTimeField()
    paid_by = models.ForeignKey(
        HubUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    rows = models.JSONField(default=list)

    class Meta:
        ordering = ["-week_start"]


class HubPayAdjustment(TimeStampedModel):
    """A late increase on a paid visit (tip arrived, invoice higher), paid in the week
    of `date`, the day it was found. Decreases are left alone (Peter)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_row_id = models.CharField(max_length=300, db_index=True)
    contractor = models.ForeignKey(HubUser, on_delete=models.CASCADE, related_name="pay_adjustments")
    visit = models.ForeignKey(
        HubPayVisit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    date = models.DateField(db_index=True)
    note = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-date"]


class HubPayEmail(TimeStampedModel):
    """One attempt to email a contractor their pay for a paid week (sent through GHL)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    week = models.ForeignKey(HubPayWeek, on_delete=models.CASCADE, related_name="emails")
    contractor = models.ForeignKey(HubUser, on_delete=models.CASCADE, related_name="pay_emails")
    to_email = models.EmailField()
    subject = models.CharField(max_length=255)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    ok = models.BooleanField(default=False)
    sent_by = models.ForeignKey(
        HubUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]


class HubPayChangeLog(models.Model):
    """Who changed what in contractor pay, and when."""

    id = models.BigAutoField(primary_key=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    changed_by = models.ForeignKey(
        HubUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    action = models.CharField(max_length=64)
    detail = models.JSONField(default=dict)

    class Meta:
        ordering = ["-created_at"]



class HubRatingCategory(models.Model):
    """Something people are rated on (Teamwork, Punctuality...). Peter can add more.
    applies_to lists the rating kinds that ask it: technician, trainee, team_leader, manager."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)
    # Shown under the category when rating, so people know how to judge it.
    description = models.TextField(blank=True, default="")
    applies_to = models.JSONField(default=list, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "created_at"]

    def __str__(self) -> str:
        return self.name


class HubRatingConfig(models.Model):
    """One row: who the manager is and how often each kind of rating can be given."""

    manager = models.ForeignKey(
        HubUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # {"technician": ["week"], "trainee": ["day"], ...}; values from day/week/month.
    frequencies = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class HubRating(models.Model):
    """One person rating another for one period. Anonymous to the person rated;
    admins (except the person rated) can see the rater."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    rater = models.ForeignKey(HubUser, on_delete=models.CASCADE, related_name="ratings_given")
    ratee = models.ForeignKey(HubUser, on_delete=models.CASCADE, related_name="ratings_received")
    kind = models.CharField(max_length=20)
    period = models.CharField(max_length=10)
    period_start = models.DateField()
    # [{"category_id": "...", "name": "Teamwork", "score": 4}, ...]
    scores = models.JSONField(default=list)
    comment = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period_start", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["rater", "ratee", "kind", "period", "period_start"],
                name="hub_rating_once_per_period",
            )
        ]
        indexes = [models.Index(fields=["ratee", "period_start"])]


class HubAnnouncement(models.Model):
    """A message sent to chosen staff by email, text and/or the bell. Kept as a record."""

    class Status(models.TextChoices):
        SENDING = "sending", "Sending"
        DONE = "done", "Done"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=150)
    message = models.TextField()
    send_email = models.BooleanField(default=False)
    send_sms = models.BooleanField(default=False)
    # What was picked: {"roles": [...], "areas": [...], "positions": [...], "user_ids": [...]}
    audience = models.JSONField(default=dict, blank=True)
    sent_by = models.ForeignKey(
        HubUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="announcements_sent"
    )
    sent_by_name = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.SENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    # Last time sending made progress: lets a send cut off by a restart be resent.
    touched_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title


class HubAnnouncementRecipient(models.Model):
    """One person an announcement went to, with how each channel went."""

    class Delivery(models.TextChoices):
        NONE = "", "Not sent this way"
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        MISSING = "missing", "No address"

    announcement = models.ForeignKey(
        HubAnnouncement, on_delete=models.CASCADE, related_name="recipients"
    )
    user = models.ForeignKey(
        HubUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="announcements_received"
    )
    name = models.CharField(max_length=255)
    email = models.CharField(max_length=254, blank=True, default="")
    phone = models.CharField(max_length=64, blank=True, default="")
    email_status = models.CharField(max_length=10, choices=Delivery.choices, blank=True, default="")
    sms_status = models.CharField(max_length=10, choices=Delivery.choices, blank=True, default="")

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["announcement", "user"], name="hub_announcement_once_per_user")
        ]

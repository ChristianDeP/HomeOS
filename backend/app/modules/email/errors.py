class MailSyncError(Exception):
    """A mailbox read failed in a way the settings screen can explain."""

    def __init__(self, user_message: str):
        self.user_message = user_message
        super().__init__(user_message)

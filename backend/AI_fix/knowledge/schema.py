from dataclasses import dataclass


@dataclass(frozen=True)
class Guidance:
    key: str
    version: int
    cwes: tuple[str, ...]
    language: str
    framework: str
    supported: tuple[str, ...]
    required: str
    preserve: str
    apis: str
    review: str
    verify: str

    def __post_init__(self):
        fields = (self.key, self.language, self.framework, self.required, self.preserve,
                  self.apis, self.review, self.verify)
        if self.version < 1 or not self.cwes or not self.supported or not all(s.strip() for s in fields):
            raise ValueError("Incomplete guidance record")

    def render(self):
        return (
            f"[{self.key} v{self.version}] {self.required}\n"
            f"Preserve {self.preserve}\n"
            f"Reuse only available APIs. {self.apis}\n"
            f"Require human review for {self.review}\n"
            f"Recommend checks for {self.verify} Do not claim these tests ran."
        )

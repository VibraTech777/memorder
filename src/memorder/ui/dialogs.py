from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, OptionList
from textual.widgets.option_list import Option


class Choice(ModalScreen[str]):
    """Multiple-choice question; Escape returns "cancel"."""

    BINDINGS = [("escape", "dismiss('cancel')", "Cancel")]
    DEFAULT_CSS = """
    Choice { align: center middle; }
    Choice > Vertical { width: 70; height: auto; border: thick $warning; background: $surface; padding: 1 2; }
    Choice Horizontal { height: auto; margin-top: 1; align-horizontal: right; }
    Choice Button { margin-left: 2; }
    """

    def __init__(self, question: str, choices: dict[str, str]) -> None:
        super().__init__()
        self.question = question
        self.choices = {**choices, "cancel": "Cancel"}

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(self.question, markup=False)
            with Horizontal():
                for key, text in self.choices.items():
                    yield Button(text, id=key)

    def on_mount(self) -> None:
        self.query_one("#cancel", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id)


class NewFile(ModalScreen[str | None]):
    """Ask for the path of a file to create: pick a usual location or type any path."""

    BINDINGS = [("escape", "dismiss(None)", "Cancel")]
    DEFAULT_CSS = """
    NewFile { align: center middle; }
    NewFile > Vertical { width: 80; height: auto; border: thick $primary; background: $surface; padding: 1 2; }
    NewFile OptionList { height: auto; max-height: 9; margin: 1 0; }
    NewFile Horizontal { height: auto; margin-top: 1; align-horizontal: right; }
    NewFile Button { margin-left: 2; }
    """

    def __init__(self, agent: str, choices: list[str]) -> None:
        super().__init__()
        self.agent = agent
        self.choices = choices

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(f"New instruction file for {self.agent}", markup=False)
            yield OptionList(*(Option(Text(c), id=c) for c in self.choices))
            yield Input(placeholder="Path, relative to the launch directory (~ allowed)")
            with Horizontal():
                yield Button("Create", id="create", variant="primary")
                yield Button("Cancel", id="cancel")

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        field = self.query_one(Input)
        field.value = event.option.id
        field.focus()

    def on_input_submitted(self) -> None:
        self.submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "create":
            self.submit()
        else:
            self.dismiss(None)

    def submit(self) -> None:
        if value := self.query_one(Input).value.strip():
            self.dismiss(value)

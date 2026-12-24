from abc import ABC, abstractmethod

class LLMBase(ABC):
    @abstractmethod
    def generate(self, prompt: str) -> str:
        """
        Take a prompt, return the model's output text.
        """
        pass

import warnings

warnings.filterwarnings("ignore", message="The garbage collector is trying to clean up non-checked-in connection")
warnings.filterwarnings("ignore", category=ResourceWarning, message=".*unclosed.*")

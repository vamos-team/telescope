package com.telescope.research.filing.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record FilingSearchQuery(@NotBlank @Size(max = 200) String q) {
}

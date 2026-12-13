document.addEventListener("DOMContentLoaded", () => {
    const menuButton = document.querySelector(".menu-toggle");
    const navigation = document.querySelector("#primary-navigation");

    if (menuButton && navigation) {
        menuButton.addEventListener("click", () => {
            const isOpen = menuButton.getAttribute("aria-expanded") === "true";
            menuButton.setAttribute("aria-expanded", String(!isOpen));
            navigation.classList.toggle("is-open", !isOpen);
        });
    }

    const productGallery = document.querySelector("[data-product-gallery]");
    if (productGallery) {
        const mainImage = productGallery.querySelector("[data-gallery-main]");
        const galleryButtons = productGallery.querySelectorAll("[data-gallery-image]");
        galleryButtons.forEach((button) => {
            button.addEventListener("click", () => {
                if (!mainImage) {
                    return;
                }
                mainImage.src = button.dataset.gallerySrc;
                galleryButtons.forEach((item) => {
                    const isActive = item === button;
                    item.classList.toggle("is-active", isActive);
                    item.setAttribute("aria-pressed", String(isActive));
                });
            });
        });
    }

    const addressSelect = document.querySelector("#address-select");
    const addressFields = document.querySelector("#new-address-fields");
    if (addressSelect && addressFields) {
        const syncAddressFields = () => {
            const showNewAddress = !addressSelect.value;
            addressFields.hidden = !showNewAddress;
            addressFields.querySelectorAll("input").forEach((input) => {
                input.disabled = !showNewAddress;
                input.required = showNewAddress && input.name !== "line2";
            });
        };
        addressSelect.addEventListener("change", syncAddressFields);
        syncAddressFields();
    }

    const adminMenuButton = document.querySelector(".admin-menu-toggle");
    const adminSidebar = document.querySelector("#admin-sidebar");
    if (adminMenuButton && adminSidebar) {
        adminMenuButton.addEventListener("click", () => {
            const isOpen = adminMenuButton.getAttribute("aria-expanded") === "true";
            adminMenuButton.setAttribute("aria-expanded", String(!isOpen));
            document.body.classList.toggle("admin-nav-open", !isOpen);
        });
        document.addEventListener("click", (event) => {
            if (
                document.body.classList.contains("admin-nav-open")
                && !adminSidebar.contains(event.target)
                && !adminMenuButton.contains(event.target)
            ) {
                document.body.classList.remove("admin-nav-open");
                adminMenuButton.setAttribute("aria-expanded", "false");
            }
        });
    }

    document.addEventListener("click", (event) => {
        const addButton = event.target.closest("[data-add-option]");
        if (addButton) {
            const optionType = addButton.dataset.addOption;
            const container = document.querySelector(`#product-${optionType}-options`);
            const template = document.querySelector(`#${optionType}-option-template`);
            if (container && template) {
                container.append(template.content.cloneNode(true));
            }
            return;
        }

        const removeButton = event.target.closest("[data-remove-option]");
        if (removeButton) {
            const optionRow = removeButton.closest(".product-option-row");
            if (optionRow) {
                optionRow.remove();
            }
        }
    });

    document.addEventListener("input", (event) => {
        const row = event.target.closest(".color-option-row");
        if (!row) {
            return;
        }
        const picker = row.querySelector("[data-color-picker]");
        const code = row.querySelector("[data-color-code]");
        if (event.target === picker && code) {
            code.value = picker.value.toUpperCase();
        } else if (event.target === code && picker && /^#[0-9a-f]{6}$/i.test(code.value)) {
            picker.value = code.value;
        }
    });

    const productImageInput = document.querySelector("#product-image-input");
    const imageDropZone = document.querySelector("#product-image-drop-zone");
    const imagePreview = document.querySelector("#product-image-preview");
    const imageFileName = document.querySelector("#product-image-name");
    const imageHelp = document.querySelector("#product-image-help");
    if (productImageInput && imageDropZone && imagePreview && imageFileName && imageHelp) {
        let previewUrl = null;
        const defaultHelp = imageHelp.textContent.trim();
        const initialPreviewImage = imagePreview.querySelector("img");
        const initialPreviewSrc = initialPreviewImage ? initialPreviewImage.getAttribute("src") : null;
        const initialPreviewAlt = initialPreviewImage ? initialPreviewImage.alt : "";
        const initialFileName = imageFileName.textContent.trim();
        const allowedImage = /\.(jpe?g|png|webp)$/i;
        const maxImageBytes = 8 * 1024 * 1024;
        const restorePreview = () => {
            if (previewUrl) {
                URL.revokeObjectURL(previewUrl);
                previewUrl = null;
            }
            if (initialPreviewSrc) {
                let previewImage = imagePreview.querySelector("img");
                if (!previewImage) {
                    previewImage = document.createElement("img");
                    imagePreview.replaceChildren(previewImage);
                }
                previewImage.src = initialPreviewSrc;
                previewImage.alt = initialPreviewAlt;
            } else {
                const placeholder = document.createElement("span");
                placeholder.className = "product-image-placeholder";
                placeholder.textContent = "Image preview";
                imagePreview.replaceChildren(placeholder);
            }
            imageFileName.textContent = initialFileName;
        };
        const clearValidation = () => {
            productImageInput.setCustomValidity("");
            imageDropZone.classList.remove("is-invalid");
            imageHelp.textContent = defaultHelp;
        };
        const showFile = (file) => {
            clearValidation();
            if (!file) {
                restorePreview();
                return;
            }
            if (!allowedImage.test(file.name) || file.size > maxImageBytes) {
                const message = "Choose a JPG, PNG, or WEBP image no larger than 8 MB.";
                productImageInput.value = "";
                restorePreview();
                productImageInput.setCustomValidity(message);
                imageDropZone.classList.add("is-invalid");
                imageHelp.textContent = message;
                return;
            }
            if (previewUrl) {
                URL.revokeObjectURL(previewUrl);
            }
            previewUrl = URL.createObjectURL(file);
            let previewImage = imagePreview.querySelector("img");
            if (!previewImage) {
                previewImage = document.createElement("img");
                imagePreview.replaceChildren(previewImage);
            }
            previewImage.src = previewUrl;
            previewImage.alt = `Preview of ${file.name}`;
            imageFileName.textContent = file.name;
            imageHelp.textContent = file.size < 1024 * 1024
                ? `${Math.max(1, Math.ceil(file.size / 1024))} KB`
                : `${(file.size / (1024 * 1024)).toFixed(2)} MB`;
        };

        productImageInput.addEventListener("change", () => showFile(productImageInput.files[0]));
        imageDropZone.addEventListener("dragover", (event) => {
            event.preventDefault();
            imageDropZone.classList.add("is-dragging");
        });
        imageDropZone.addEventListener("dragleave", () => {
            imageDropZone.classList.remove("is-dragging");
        });
        imageDropZone.addEventListener("drop", (event) => {
            event.preventDefault();
            imageDropZone.classList.remove("is-dragging");
            const file = event.dataTransfer.files[0];
            if (!file) {
                return;
            }
            const transfer = new DataTransfer();
            transfer.items.add(file);
            productImageInput.files = transfer.files;
            showFile(file);
        });
        window.addEventListener("pagehide", () => {
            if (previewUrl) {
                URL.revokeObjectURL(previewUrl);
            }
        }, { once: true });
    }

    const productGalleryInput = document.querySelector("#product-gallery-images");
    const productGalleryHelp = document.querySelector("#product-gallery-help");
    if (productGalleryInput && productGalleryHelp) {
        const defaultGalleryHelp = productGalleryHelp.textContent.trim();
        const galleryImageLimit = 5;
        const galleryImageSizeLimit = 8 * 1024 * 1024;
        const allowedGalleryImage = /\.(jpe?g|png|webp)$/i;
        productGalleryInput.addEventListener("change", () => {
            const files = Array.from(productGalleryInput.files);
            let message = "";
            if (files.length > galleryImageLimit) {
                message = `Choose no more than ${galleryImageLimit} extra images.`;
            } else if (files.some((file) => (
                !allowedGalleryImage.test(file.name) || file.size > galleryImageSizeLimit
            ))) {
                message = "Each extra image must be JPG, PNG, or WEBP and no larger than 8 MB.";
            }
            productGalleryInput.setCustomValidity(message);
            productGalleryHelp.textContent = message || (
                files.length
                    ? `${files.length} extra image${files.length === 1 ? "" : "s"} selected.`
                    : defaultGalleryHelp
            );
        });
    }

    document.querySelectorAll("form[data-confirm]").forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (!window.confirm(form.dataset.confirm)) {
                event.preventDefault();
            }
        });
    });
});

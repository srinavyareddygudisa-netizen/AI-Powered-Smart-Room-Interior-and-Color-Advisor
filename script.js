document.addEventListener("DOMContentLoaded", function () {
  var imageInput = document.getElementById("room_image");
  var preview = document.getElementById("image-preview");
  var previewUrl = null;
  if (imageInput && preview) {
    imageInput.addEventListener("change", function () {
      var file = imageInput.files && imageInput.files[0];
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
        previewUrl = null;
      }
      if (!file) {
        preview.removeAttribute("src");
        preview.classList.add("d-none");
        return;
      }
      var hasValidExtension = /\.(jpe?g|png)$/i.test(file.name || "");
      if (!["image/jpeg", "image/png"].includes(file.type) && !(file.type === "" && hasValidExtension)) {
        imageInput.setCustomValidity("Please select a JPG or PNG image.");
        imageInput.reportValidity();
        imageInput.value = "";
        preview.removeAttribute("src");
        preview.classList.add("d-none");
        return;
      }
      imageInput.setCustomValidity("");
      previewUrl = URL.createObjectURL(file);
      preview.src = previewUrl;
      preview.classList.remove("d-none");
    });
  }

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  var cameraStream = null;
  var startCamera = document.getElementById("start-camera");
  var captureButton = document.getElementById("capture-photo");
  var cameraSubmit = document.getElementById("camera-submit");
  var video = document.getElementById("camera-preview");
  var canvas = document.getElementById("camera-canvas");
  var capturedPreview = document.getElementById("captured-preview");
  var cameraStatus = document.getElementById("camera-status");
  var cameraImage = document.getElementById("camera-image");

  if (startCamera && video) {
    startCamera.addEventListener("click", async function () {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        cameraStatus.textContent = "Camera capture is not supported by this browser.";
        return;
      }
      try {
        cameraStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
        video.srcObject = cameraStream;
        await video.play();
        cameraStatus.textContent = "Camera ready.";
        captureButton.classList.remove("d-none");
        startCamera.classList.add("d-none");
      } catch (error) {
        cameraStatus.textContent = "Camera permission was denied or no camera is available.";
      }
    });
    captureButton.addEventListener("click", function () {
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      if (!canvas.width || !canvas.height) return;
      canvas.getContext("2d").drawImage(video, 0, 0);
      canvas.toBlob(function (blob) {
        if (!blob) return;
        var file = new File([blob], "captured-room.jpg", { type: "image/jpeg" });
        var transfer = new DataTransfer();
        transfer.items.add(file);
        cameraImage.files = transfer.files;
        capturedPreview.src = URL.createObjectURL(blob);
        capturedPreview.classList.remove("d-none");
        video.classList.add("d-none");
        cameraStatus.textContent = "Photo captured. Retake or analyze.";
        captureButton.textContent = "Retake photo";
        captureButton.onclick = function () {
          capturedPreview.classList.add("d-none");
          video.classList.remove("d-none");
          cameraStatus.textContent = "Camera ready.";
        };
        cameraSubmit.classList.remove("d-none");
      }, "image/jpeg", 0.88);
    });
  }

  var voiceButton = document.getElementById("voice-button");
  var chatInput = document.getElementById("chat-input");
  if (voiceButton && chatInput) {
    var SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      voiceButton.title = "Voice input is not supported; type your question";
    } else {
      var recognition = new SpeechRecognition();
      recognition.lang = document.documentElement.lang || "en-US";
      recognition.interimResults = false;
      voiceButton.addEventListener("click", function () {
        recognition.start();
        voiceButton.textContent = "●";
      });
      recognition.addEventListener("result", function (event) {
        chatInput.value = event.results[0][0].transcript;
        voiceButton.textContent = "🎙";
      });
      recognition.addEventListener("error", function () {
        voiceButton.textContent = "🎙";
      });
    }
  }

  document.querySelectorAll("[data-copy-hex]").forEach(function (element) {
    element.addEventListener("click", async function () {
      await navigator.clipboard.writeText(element.dataset.copyHex);
      element.textContent = "Copied";
    });
  });

  document.querySelectorAll("[data-loading-form]").forEach(function (form) {
    form.addEventListener("submit", function () {
      var button = form.querySelector('button[type="submit"]');
      if (!button) return;
      button.disabled = true;
      button.textContent = button.dataset.loadingText || "Working...";
    });
  });
});

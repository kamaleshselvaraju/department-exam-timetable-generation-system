window.onload = function () {

    loadProfile();

}

// ===============================
// Load Faculty Profile
// ===============================

function loadProfile() {

    fetch("/get_faculty_profile")

        .then(response => response.json())

        .then(data => {

            document.getElementById("faculty_id").textContent =
                data.faculty_id;

            document.getElementById("faculty_name").textContent =
                data.faculty_name;

            document.getElementById("department").textContent =
                data.department;

            document.getElementById("designation").textContent =
                data.designation;

            document.getElementById("email").textContent =
                data.email;

        })

        .catch(error => {

            console.log(error);

            alert("Unable to load profile.");

        });

}
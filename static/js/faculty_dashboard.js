window.onload = function () {

    fetch("/get_faculty_dashboard")

        .then(response => response.json())

        .then(data => {

            document.getElementById("faculty_name").textContent =
                data.faculty_name;

            document.getElementById("department").textContent =
                "Department : " + data.department;

        });

}

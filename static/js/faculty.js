function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "'":"&#39;"}[ch]));
}

document.getElementById("save").addEventListener("click", saveFaculty);
document.getElementById("update").addEventListener("click", updateFaculty);
document.getElementById("delete").addEventListener("click", deleteFaculty);
document.getElementById("clear").addEventListener("click", clearForm);
let selectedId = "";

window.onload = function () {

    loadFaculty();

    document.getElementById("search")
        .addEventListener("keyup", searchFaculty);

}

function loadFaculty() {
    fetch("/get_faculty")
        .then(res => res.json())
        .then(data => {
            const table = data.map(f => `
                <tr data-record="${encodeURIComponent(JSON.stringify(f))}" style="cursor:pointer">
                    <td>${escapeHtml(f.faculty_name)}</td>
                    <td>${escapeHtml(f.department)}</td>
                    <td>${escapeHtml(f.designation)}</td>
                    <td>${escapeHtml(f.email)}</td>
                </tr>`).join("");
            const target = document.getElementById("facultyTable");
            target.innerHTML = table;
            target.querySelectorAll("tr[data-record]").forEach(row => row.addEventListener("click", () => {
                const f = JSON.parse(decodeURIComponent(row.dataset.record));
                selectFaculty(f.faculty_id, f.faculty_name, f.department, f.designation, f.email);
            }));
        })
        .catch(error => console.error("Faculty loading error:", error));
}

function saveFaculty() {

    fetch("/add_faculty", {

        method: "POST",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({

            faculty_name: document.getElementById("faculty_name").value,

            department: document.getElementById("department").value,

            designation: document.getElementById("designation").value,

            // phone: document.getElementById("phone").value
            email: document.getElementById("email").value

        })

    })

        .then(res => res.json())

        .then(data => {

            alert(data.message || "Account creation request completed.");

            loadFaculty();

            clearForm();

        });

}

// function selectFaculty(id, name, dept, desig, phone) {

//     selectedId = id;

//     document.getElementById("faculty_name").value = name;

//     document.getElementById("department").value = dept;

//     document.getElementById("designation").value = desig;

//     document.getElementById("phone").value = phone;

// }

function selectFaculty(id, name, dept, desig, email) {

    selectedId = id;

    document.getElementById("faculty_name").value = name;

    document.getElementById("department").value = dept;

    document.getElementById("designation").value = desig;

    document.getElementById("email").value = email;

}

// function updateFaculty() {

//     fetch("/update_faculty/" + selectedId, {

//         method: "PUT",

//         headers: {

//             "Content-Type": "application/json"

//         },

//         body: JSON.stringify({

//             faculty_name: document.getElementById("faculty_name").value,

//             department: document.getElementById("department").value,

//             designation: document.getElementById("designation").value,

//             phone: document.getElementById("phone").value

//         })

//     })

//         .then(res => res.json())

//         .then(data => {

//             alert(data.message);

//             loadFaculty();

//             clearForm();

//         });

// }

function updateFaculty() {

    fetch("/update_faculty/" + selectedId, {

        method: "PUT",

        headers: {

            "Content-Type": "application/json"

        },

        body: JSON.stringify({

            faculty_name: document.getElementById("faculty_name").value,

            department: document.getElementById("department").value,

            designation: document.getElementById("designation").value,

            email: document.getElementById("email").value

        })

    })

        .then(res => res.json())

        .then(data => {

            alert(data.message);

            loadFaculty();

            clearForm();

        });

}

function deleteFaculty() {

    fetch("/delete_faculty/" + selectedId, {

        method: "DELETE"

    })

        .then(res => res.json())

        .then(data => {

            alert(data.message);

            loadFaculty();

            clearForm();

        });

}

function clearForm() {

    selectedId = "";

    document.getElementById("faculty_name").value = "";

    document.getElementById("designation").value = "";

    document.getElementById("email").value = "";

    document.getElementById("department").selectedIndex = 0;

}

//=========================================
// Search Faculty
//=========================================

function searchFaculty() {

    let value =
        document.getElementById("search")
            .value
            .toLowerCase()
            .trim();

    let rows =
        document.querySelectorAll("#facultyTable tr");

    rows.forEach(function (row) {

        let text =
            row.innerText.toLowerCase();

        row.style.display =
            text.includes(value)
                ? ""
                : "none";

    });

}